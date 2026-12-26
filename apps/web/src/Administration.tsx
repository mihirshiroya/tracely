import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { project, switchProject } from "./project";
import { api } from "./main";

type Rate = {
  model: string;
  id: string;
  effective: string | null;
  until: string | null;
  fresh: string;
  cached: string;
  output: string;
};
type Member = { subject: string; role: string; pending: boolean };
type Reservation = {
  experiment: string;
  token: string;
  maximum: string;
  claimed: string;
};
export function Administration() {
  const [message, show] = useState("");
  const query = useQuery({
    queryKey: ["administration", project],
    refetchInterval: 30000,
    queryFn: async () => {
      const [members, rates, reservations, rules, health] = await Promise.all(
        ["members", "rates", "reservations", "publication-rules", "health"].map(
          (p) => api(project + "/" + p),
        ),
      );
      return {
        health,
        members: members as Member[],
        rates: rates as Rate[],
        reservations: reservations as Reservation[],
        rules: rules as Record<string, { budget: string }>,
      };
    },
  });
  async function change(path: string, body?: unknown, method = "POST") {
    try {
      const result = await api(project + "/" + path, method, body);
      if (path === "organizations") return switchProject(result.id);
      await query.refetch();
      show(
        path === "metrics/rebuild"
          ? "Minutes queued for rebuild " + result.queued
          : "Saved changes",
      );
    } catch (e) {
      show(String(e));
    }
  }
  const data = query.data;
  if (!data)
    return (
      <p>
        {query.isError
          ? "Could not load administration"
          : "Loading administration…"}
      </p>
    );
  return (
    <>
      <details>
        <summary>Service health and adoption</summary>
        <p>
          Past seven days · {data.health.recent_traces} traces ·{" "}
          {data.health.weekly_comparisons} comparisons ·{" "}
          {data.health.infrastructure_errors} runner errors
        </p>
        <p>
          Time to first trace in seconds ·{" "}
          {data.health.first_trace_seconds ?? "Unavailable"}
        </p>
        <p>
          Open USD reservations {data.health.runner_reservations} ·{" "}
          {data.health.unscored} unscored assessments ·{" "}
          {data.health.failed_deliveries} failed notifications
        </p>
        {data.health.dead_letters.map((id: string) => (
          <p key={id}>
            Batch {id}{" "}
            <button onClick={() => change("queue/" + id + "/replay")}>
              Replay failed batch
            </button>
          </p>
        ))}
      </details>
      <details>
        <summary>Members and organizations</summary>
        {data.members.map((m) => (
          <form
            key={m.subject}
            onSubmit={(e) => {
              e.preventDefault();
              const action = new FormData(e.currentTarget).get("action");
              if (confirm("Apply " + action + " to " + m.subject + "?"))
                change("members", { action, subject: m.subject });
            }}
          >
            <label>
              {m.subject} {m.pending ? "(invited)" : ""}
              <select
                name="action"
                defaultValue={m.pending ? "revoke" : m.role}
              >
                {(m.pending
                  ? ["revoke"]
                  : ["viewer", "reviewer", "engineer", "admin", "remove"]
                ).map((r) => (
                  <option key={r}>{r}</option>
                ))}
              </select>
            </label>
            <button>Apply membership change</button>
          </form>
        ))}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            change(
              "organizations",
              Object.fromEntries(new FormData(e.currentTarget)),
            );
          }}
        >
          <label>
            Organization ID
            <input required pattern="[a-z][a-z0-9\-]{2,48}" name="name" />
          </label>
          <label>
            Initial project ID
            <input required pattern="[a-z][a-z0-9\-]{2,48}" name="initial" />
          </label>
          <button>Found organization and switch</button>
        </form>
      </details>
      <details>
        <summary>Rate history and metrics</summary>
        <p>
          USD per million tokens, in fresh input, cached input and output order.
          New rates apply from the selected UTC time and can change historical
          estimates. Reported charges take priority.
        </p>
        {data.rates.map((r) => (
          <p key={r.id}>
            {r.model} · {r.effective ?? "Beginning"} to {r.until ?? "present"} ·{" "}
            {r.fresh} / {r.cached} / {r.output}
          </p>
        ))}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const fields = Object.fromEntries(new FormData(e.currentTarget));
            change("rates", { ...fields, effective: fields.effective + "Z" });
          }}
        >
          <label>
            Priced model
            <select name="model">
              {[
                "fixture",
                "gpt-4o",
                "gpt-4o-mini",
                "gpt-4.1",
                "gpt-4.1-mini",
              ].map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          </label>
          <label>
            Effective UTC
            <input required type="datetime-local" name="effective" />
          </label>
          {["fresh", "cached", "output"].map((field) => (
            <label key={field}>
              {field} USD
              <input required name={field} type="number" min="0" step="any" />
            </label>
          ))}
          <button>Publish rate</button>
        </form>
        <button onClick={() => change("metrics/rebuild")}>
          Rebuild minute summaries
        </button>
      </details>
      <details>
        <summary>Publication triggers and reservations</summary>
        {Object.entries(data.rules).map(([label, rule]) => (
          <p key={label}>
            {label} · USD {rule.budget} per run{" "}
            <button
              onClick={() =>
                change("publication-rules/" + label, undefined, "DELETE")
              }
            >
              Disable trigger
            </button>
          </p>
        ))}
        <p>
          Stop the runner and verify the provider record before settling.
          Release funds only if no call was dispatched. Charged calls without
          results are excluded from scoring.
        </p>
        {data.reservations.map((r) => (
          <form
            key={r.token}
            onSubmit={(e) => {
              e.preventDefault();
              if (confirm("Settle this reservation permanently?"))
                change("experiments/" + r.experiment + "/settle", {
                  token: r.token,
                  ...Object.fromEntries(new FormData(e.currentTarget)),
                });
            }}
          >
            <p>
              Run {r.experiment} · {r.claimed} · up to USD {r.maximum} · Claim{" "}
              {r.token}
            </p>
            <label>
              Provider outcome
              <select name="decision">
                <option value="charged">Charged without result</option>
                <option value="not_dispatched">
                  Confirmed never dispatched
                </option>
              </select>
            </label>
            <label>
              Provider reference
              <input name="reference" required />
            </label>
            <label>
              Actual USD
              <input
                name="usd"
                type="number"
                required
                min="0"
                max={r.maximum}
                step="any"
              />
            </label>
            <button>Settle reservation</button>
          </form>
        ))}
      </details>
      <p role="status">{message}</p>
    </>
  );
}

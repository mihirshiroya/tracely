import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./main";
import { project } from "./project";

const labels = {
  stale_minutes: "Mark running requests incomplete after (minutes)",
  backlog_seconds: "Alert on queue age (seconds)",
  cooldown_minutes: "Notification cooldown (minutes)",
  metadata_days: "Metadata days (1–30)",
  content_days: "Content days (1–7)",
  quota: "Batch limit per minute",
  error_percent: "Error threshold (%)",
  min_requests: "Minimum completed requests",
  sample_percent: "Advisory sample (%)",
};
export function Settings() {
  const [notice, report] = useState("");
  const query = useQuery({
    queryKey: ["policy"],
    queryFn: () => api(project + "/settings"),
    refetchOnWindowFocus: false,
  });
  const d = query.data;
  return (
    <details>
      <summary>Privacy, limits and access</summary>
      {query.isError ? (
        <p>Settings unavailable</p>
      ) : !d ? (
        <p>Loading…</p>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const policy = Object.fromEntries(
              Object.keys(labels).map((k) => [k, Number(f.get(k))]),
            );
            if (
              d.capture &&
              !f.has("capture") &&
              !confirm(
                "Disabling capture permanently clears stored payloads. Continue?",
              )
            )
              return;
            api(project + "/settings", "PUT", {
              daily_usd: f.get("daily_usd") || null,
              calls_per_minute: f.get("calls_per_minute") || null,
              concurrent_calls: f.get("concurrent_calls") || null,
              latency_ms: f.get("latency_ms") || null,
              tool_error_percent: f.get("tool_error_percent") || null,
              cost_usd: f.get("cost_usd") || null,
              ...policy,
              capture: f.has("capture"),
              judging: f.has("judging"),
            })
              .then(() => {
                report("Policy saved");
                query.refetch();
              })
              .catch(() => report("Check limits, retention and consent"));
          }}
        >
          <p>
            Use sanitized synthetic data only. Content requires explicit
            approval in the SDK. Disabling capture erases stored payloads.
          </p>
          <label>
            <input type="checkbox" name="capture" defaultChecked={d.capture} />
            Store approved content
          </label>
          <label>
            <input type="checkbox" name="judging" defaultChecked={d.judging} />
            Allow advisory evaluation
          </label>
          <div className="tools">
            {Object.entries(labels).map(([k, v]) => (
              <label key={k}>
                {v}
                <input type="number" name={k} required defaultValue={d[k]} />
              </label>
            ))}
          </div>
          <h3>Runner limits across all comparisons</h3>
          <p>
            Blank fields leave the per-run budget in effect without an
            additional project limit.
          </p>
          <label>
            Daily USD (UTC)
            <input
              type="number"
              min="0"
              step="any"
              name="daily_usd"
              defaultValue={d.daily_usd ?? ""}
            />
          </label>
          <label>
            Calls per minute
            <input
              type="number"
              min="1"
              name="calls_per_minute"
              defaultValue={d.calls_per_minute ?? ""}
            />
          </label>
          <label>
            Concurrent calls
            <input
              type="number"
              min="1"
              name="concurrent_calls"
              defaultValue={d.concurrent_calls ?? ""}
            />
          </label>
          <p>
            Optional five-minute thresholds. Leave blank to disable a signal.
          </p>
          <label>
            p95 latency (ms)
            <input
              type="number"
              min="1"
              name="latency_ms"
              defaultValue={d.latency_ms ?? ""}
            />
          </label>
          <label>
            Tool failures (%)
            <input
              type="number"
              min="0"
              max="100"
              name="tool_error_percent"
              defaultValue={d.tool_error_percent ?? ""}
            />
          </label>
          <label>
            Cost USD
            <input
              type="number"
              step="any"
              min="0"
              name="cost_usd"
              defaultValue={d.cost_usd ?? ""}
            />
          </label>
          <button>Save policy</button>
        </form>
      )}
      <h3>Invite a member</h3>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          api(
            project + "/invitations",
            "POST",
            Object.fromEntries(new FormData(e.currentTarget)),
          )
            .then(() => report("Invitation pending for seven days"))
            .catch(() => report("Check account ID and current membership"));
        }}
      >
        <label>
          Account ID
          <input name="subject" required />
        </label>
        <select aria-label="Member role" name="role">
          <option>viewer</option>
          <option>reviewer</option>
          <option>engineer</option>
        </select>
        <button>Invite</button>
      </form>
      <p role="status">{notice}</p>
    </details>
  );
}

export function Payload({ trace, span }: { trace: string; span: string }) {
  const [content, show] = useState("");
  return (
    <div>
      <button
        onClick={() =>
          api(project + "/spans/" + span + "/payload?trace=" + trace)
            .then((data) => show(JSON.stringify(data, null, 2)))
            .catch(() => show("Expired or unavailable"))
        }
      >
        Read approved content (audited)
      </button>
      {content && <pre>{content}</pre>}
    </div>
  );
}

export function Sampling() {
  const [error, fail] = useState("");
  const result = useQuery({
    queryKey: ["sampling"],
    queryFn: () => api(project + "/sampling"),
    refetchInterval: 30000,
  });
  const reviews = useQuery<[string, string, number][]>({
    queryKey: ["reviews"],
    queryFn: () => api(project + "/reviews"),
    refetchInterval: 30000,
  });
  const outcomes = useQuery<
    {
      trace: string;
      span: string;
      revision: number;
      original: number;
      adjudicated: number | null;
      disputed: boolean;
    }[]
  >({
    queryKey: ["outcomes"],
    queryFn: () => api(project + "/adjudicated"),
    refetchInterval: 30000,
  });
  const d = result.data;
  return (
    <details>
      <summary>Advisory evaluation and review</summary>
      <p>
        The local rubric checks for exact excerpts only. It cannot authorize a
        release.
      </p>
      {error && <p role="alert">{error}</p>}
      {result.isError || reviews.isError ? (
        <p>Assessment data unavailable</p>
      ) : (
        d && (
          <>
            <p>
              {d.enabled ? "Enabled" : "Disabled"} · {d.eligible} eligible ·{" "}
              {d.sampled} sampled · {d.scored} scored · {d.skipped} skipped or
              pending
            </p>
            <p>
              Decisions {d.calibration.n} · Precision{" "}
              {d.calibration.precision ?? "—"} · Recall{" "}
              {d.calibration.recall ?? "—"} · Abstentions{" "}
              {d.calibration.abstentions}
            </p>
            <p>
              Coverage{" "}
              {d.calibration.coverage == null
                ? "—"
                : (100 * d.calibration.coverage).toFixed(1) + "%"}{" "}
              · Disagreements {d.calibration.disagreement}
            </p>
            <details>
              <summary>Completed reviews</summary>
              {outcomes.isError ? (
                <p>Review history unavailable</p>
              ) : (
                outcomes.data?.map((row) => (
                  <p key={row.trace + row.span + row.revision}>
                    <code>{row.trace}</code> · Original claim score{" "}
                    {row.original} ·{" "}
                    {row.disputed
                      ? "Reviewers disagree"
                      : row.adjudicated === 1
                        ? "Human verdict supported"
                        : row.adjudicated === 0
                          ? "Human verdict unsupported"
                          : "Legacy vote"}
                  </p>
                ))
              )}
            </details>
            {reviews.data?.map(([trace, span, revision]) => (
              <section key={trace + span + revision}>
                <code>{trace}</code>
                <Payload trace={trace} span={span} />
                <p>
                  Check whether the response has direct support in the evidence.
                </p>
                {["supported", "unsupported", "abstain"].map((choice) => (
                  <button
                    key={choice}
                    onClick={async () => {
                      try {
                        await api(
                          project +
                            "/reviews/" +
                            trace +
                            "/" +
                            span +
                            "/" +
                            revision +
                            "/" +
                            choice,
                          "POST",
                        );
                        await reviews.refetch();
                        await result.refetch();
                        await outcomes.refetch();
                      } catch (e) {
                        fail(String(e));
                      }
                    }}
                  >
                    {choice}
                  </button>
                ))}
              </section>
            ))}
          </>
        )
      )}
    </details>
  );
}

import { TemplateEditor } from "./TemplateEditor";
import { project } from "./project";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./main";
type Version = { id: string; source: string; prompt?: string; count: number };
type Label = {
  revision: number;
  history: { revision: number; snapshot: string; actor: string }[];
};
const base = project;
export function Releases({ admin }: { admin: boolean }) {
  const [text, edit] = useState("");
  const [format, choose] = useState("csv");
  const [preview, update] = useState("");
  const [snapshot, pick] = useState("");
  const [label, select] = useState("staging");
  const [run, track] = useState("");
  const [msg, report] = useState("");
  const [pending, wait] = useState(false);
  const runs = useQuery<{ id: string; state: string }[]>({
    queryKey: ["history"],
    queryFn: () => api(base + "/experiments"),
  });
  const [publication, onPublish] = useState(false);
  const [recurring, repeat] = useState(false);
  const schedules = useQuery<
    {
      id: string;
      next_run: string;
      interval_hours: number;
      config: { budget: string };
      last_run: string | null;
    }[]
  >({
    queryKey: ["schedules"],
    enabled: admin,
    queryFn: () => api(base + "/schedules"),
  });
  const versions = useQuery<Version[]>({
    queryKey: ["snapshots"],
    queryFn: () => api(base + "/snapshots"),
  });
  const current = useQuery<Label>({
    queryKey: ["label", label],
    queryFn: () => api(base + "/labels/" + label),
  });
  const progress = useQuery({
    queryKey: ["progress", run],
    enabled: !!run,
    queryFn: () => api(base + "/experiments/" + run),
    refetchInterval: (q) =>
      ["queued", "running"].includes(q.state.data?.state) ? 5000 : false,
  });
  const selected = versions.data?.find((v) => v.id === snapshot);
  async function perform(action: () => Promise<void>) {
    wait(true);
    report("");
    try {
      await action();
    } catch (e) {
      report(String(e));
    } finally {
      wait(false);
    }
  }
  async function load(publish: boolean) {
    const r = await api(base + "/imports", "POST", {
      content: text,
      format,
      consent: true,
      publish,
    });
    if (r.id) {
      await versions.refetch();
      pick(r.id);
      update("");
      report("Snapshot saved");
    } else update(JSON.stringify(r, null, 2));
  }
  return (
    <details>
      <summary>Datasets, prompts and release checks</summary>
      <TemplateEditor
        key={snapshot}
        previous={selected?.prompt ? snapshot : undefined}
        published={(id) => {
          versions.refetch();
          pick(id);
          report("Prompt published");
        }}
      />
      <h3>Import sanitized examples</h3>
      <p>
        Use synthetic data only. Include external_id, input and expected. Review
        each row before publishing.
      </p>
      <select
        aria-label="Import format"
        value={format}
        onChange={(e) => {
          choose(e.target.value);
          update("");
        }}
      >
        <option>csv</option>
        <option>jsonl</option>
      </select>
      <textarea
        aria-label="Dataset rows"
        value={text}
        rows={4}
        placeholder={"external_id,input,expected\n1,order-1,defer"}
        onChange={(e) => {
          edit(e.target.value);
          update("");
        }}
      />
      <button
        disabled={pending || !text}
        onClick={() => perform(() => load(false))}
      >
        Preview rows
      </button>
      {preview && (
        <>
          <pre>{preview}</pre>
          <button
            disabled={pending || JSON.parse(preview).errors.length > 0}
            onClick={() => perform(() => load(true))}
          >
            I approve saving these rows
          </button>
        </>
      )}
      <h3>Immutable versions</h3>
      <button onClick={() => versions.refetch()}>Reload versions</button>
      {versions.isError && <p role="alert">Unable to load versions</p>}
      <select
        aria-label="Snapshot"
        value={snapshot}
        onChange={(e) => {
          pick(e.target.value);
          track("");
        }}
      >
        <option value="">Choose snapshot</option>
        {versions.data?.map((v) => (
          <option key={v.id} value={v.id}>
            {v.source} · {v.id.slice(0, 10)} · {v.count} cases
          </option>
        ))}
      </select>
      {selected && (
        <>
          <p>
            <code>{snapshot}</code>
          </p>
          {selected.prompt && (
            <>
              <p>Template · {selected.prompt}</p>
              <select
                aria-label="Label"
                value={label}
                onChange={(e) => select(e.target.value)}
              >
                <option>staging</option>
                {admin && <option>production</option>}
              </select>
              <button
                disabled={pending || !current.data}
                onClick={() =>
                  perform(async () => {
                    await api(
                      base + "/labels/" + label,
                      "PUT",
                      {
                        snapshot,
                        approved_run: label === "production" ? run : null,
                      },
                      { "If-Match": String(current.data!.revision) },
                    );
                    await current.refetch();
                    report("Label updated");
                  })
                }
              >
                Promote to {label}
              </button>
              {current.data?.history.map((h) => (
                <p key={h.revision}>
                  Revision {h.revision} · {h.actor} · {h.snapshot.slice(0, 10)}
                </p>
              ))}
            </>
          )}
          <h3>Customer runner</h3>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const fields = Object.fromEntries(
                Array.from(new FormData(e.currentTarget)).filter(
                  ([, value]) => value !== "",
                ),
              );
              perform(async () => {
                if (admin && publication) {
                  await api(base + "/publication-rules/" + label, "PUT", {
                    ...fields,
                    snapshot,
                  });
                  report("Enabled comparisons on " + label + " publication");
                  return;
                }
                if (admin && recurring) {
                  await api(base + "/schedules", "POST", {
                    ...fields,
                    start: String(fields.start) + "Z",
                    snapshot,
                  });
                  report("Schedule created");
                  await schedules.refetch();
                  return;
                }
                const result = await api(
                  base + "/experiments",
                  "POST",
                  { ...fields, snapshot },
                  { "Idempotency-Key": crypto.randomUUID() },
                );
                track(result.id);
                runs.refetch();
              });
            }}
          >
            {["baseline", "candidate"].map((k) => (
              <label key={k}>
                {k} SHA
                <input name={k} pattern="[0-9a-f]{40}" required />
              </label>
            ))}
            <details>
              <summary>Model revisions and zero baselines</summary>
              <p>
                Pin both model revisions for a blocking comparison. Changing
                both model and workflow or omitting model pins makes the run
                exploratory.
              </p>
              {["baseline", "candidate"].map((k) => (
                <label key={k}>
                  {k} model revision
                  <input name={k + "_model"} maxLength={100} />
                </label>
              ))}
              <label>
                Maximum p95 ms if baseline is zero
                <input type="number" min="0" name="absolute_latency_ms" />
              </label>
              <label>
                Maximum USD per case if baseline is zero
                <input
                  type="number"
                  min="0"
                  step="any"
                  name="absolute_cost_usd"
                />
              </label>
            </details>
            <label>
              Repetitions
              <input
                name="repetitions"
                type="number"
                min="1"
                max="10"
                defaultValue="1"
                required
              />
            </label>
            <label>
              Budget USD
              <input name="budget" required />
            </label>
            <label>
              Maximum per trial USD
              <input name="max_per_trial" required />
            </label>
            {admin && (
              <label>
                <input
                  type="checkbox"
                  checked={recurring}
                  onChange={(e) => {
                    repeat(e.target.checked);
                    onPublish(false);
                  }}
                />{" "}
                Schedule recurring runs
              </label>
            )}
            {admin && selected?.prompt && !recurring && (
              <label>
                <input
                  type="checkbox"
                  checked={publication}
                  onChange={(e) => onPublish(e.target.checked)}
                />
                Compare every new {label} publication using this budget per run
                (admin promotions only)
              </label>
            )}
            {admin && recurring && (
              <>
                <label>
                  First run UTC
                  <input type="datetime-local" name="start" required />
                </label>
                <label>
                  Repeat every (hours)
                  <input
                    type="number"
                    name="interval_hours"
                    required
                    min={1}
                    max={8760}
                    defaultValue={24}
                  />
                </label>
                <p>The budget applies separately to each scheduled run.</p>
              </>
            )}
            <button disabled={pending}>
              {admin && publication
                ? "Enable publication trigger"
                : admin && recurring
                  ? "Create schedule"
                  : "Queue comparison"}
            </button>
          </form>
        </>
      )}
      {admin && (
        <details>
          <summary>Active schedules</summary>
          {schedules.isError ? (
            <p>Schedules unavailable</p>
          ) : !schedules.data?.length ? (
            <p>No active schedules</p>
          ) : (
            schedules.data.map((s) => (
              <section key={s.id}>
                Next {s.next_run} · Every {s.interval_hours} hours · USD{" "}
                {s.config.budget} per run
                {s.last_run && (
                  <button onClick={() => track(s.last_run!)}>
                    View last run
                  </button>
                )}
                <button
                  disabled={pending}
                  onClick={() =>
                    perform(async () => {
                      await api(base + "/schedules/" + s.id, "DELETE");
                      await schedules.refetch();
                    })
                  }
                >
                  Stop schedule
                </button>
              </section>
            ))
          )}
        </details>
      )}
      <select
        aria-label="Recent comparisons"
        value={run}
        onChange={(e) => track(e.target.value)}
      >
        <option value="">Recent comparisons</option>
        {runs.data?.map((r) => (
          <option key={r.id} value={r.id}>
            {r.state} · {r.id}
          </option>
        ))}
      </select>
      <label>
        Run ID
        <input value={run} onChange={(e) => track(e.target.value)} />
      </label>
      {progress.data && (
        <>
          <p>
            {progress.data.state} · {progress.data.completed}/
            {progress.data.total} completed · USD {progress.data.spent} spent ·
            USD {progress.data.reserved} reserved
          </p>
          <details>
            <summary>Frozen comparison manifest</summary>
            <pre>{JSON.stringify(progress.data.manifest, null, 2)}</pre>
          </details>
          <a
            href={"/api" + base + "/experiments/" + run + "/results"}
            download="scores.json"
          >
            Download scores
          </a>
          {admin &&
            ["budget_stopped", "canceled"].includes(progress.data.state) && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const maximum = new FormData(e.currentTarget).get("budget");
                  perform(async () => {
                    await api(
                      base + "/experiments/" + run + "/resume",
                      "POST",
                      { maximum },
                    );
                    await progress.refetch();
                  });
                }}
              >
                <label>
                  Approved total USD
                  <input name="budget" required />
                </label>
                <button>Resume unfinished trials</button>
              </form>
            )}
          {progress.data.completed > 0 && (
            <Comparison
              key={run}
              run={run}
              completed={progress.data.completed}
            />
          )}
          {progress.data.gate ? (
            <pre>{JSON.stringify(progress.data.gate, null, 2)}</pre>
          ) : (
            <button
              disabled={pending}
              onClick={() =>
                perform(async () => {
                  await api(base + "/experiments/" + run + "/cancel", "POST");
                  await progress.refetch();
                })
              }
            >
              Cancel queued work
            </button>
          )}
        </>
      )}
      {progress.isError && <p role="alert">Unable to load run</p>}
      <p role="status">{msg}</p>
    </details>
  );
}

type Pair = {
  case: number;
  repetition: number;
  tags: string[];
  output_changed: boolean | null;
  regression: boolean;
  baseline: { reason: string };
  candidate: { reason: string };
  latency_delta_ms: number;
  cost_delta_usd: string;
};
function Comparison({ run, completed }: { run: string; completed: number }) {
  const [tag, filter] = useState("");
  const path = base + "/experiments/" + run + "/pairs";
  const pairs = useQuery<Pair[]>({
    queryKey: ["pairs", run, completed],
    queryFn: () => api(path),
  });
  const rows =
    pairs.data?.filter((row) => !tag || row.tags.includes(tag)) ?? [];
  return (
    <details>
      <summary>Compare paired results</summary>
      {pairs.isError ? (
        <p>Unable to load comparisons</p>
      ) : (
        <>
          <label>
            Case tag
            <select value={tag} onChange={(e) => filter(e.target.value)}>
              <option value="">All tags</option>
              {Array.from(new Set(pairs.data?.flatMap((row) => row.tags)))
                .sort()
                .map((t) => (
                  <option key={t}>{t}</option>
                ))}
            </select>
          </label>
          <p>
            {rows.length} pairs · {rows.filter((row) => row.regression).length}{" "}
            regressions · Showing first 100
          </p>
          <a
            href={"/api" + path + "?tag=" + encodeURIComponent(tag)}
            download="comparisons.json"
          >
            Download filtered comparisons
          </a>
          {rows.slice(0, 100).map((row) => (
            <p key={row.case + "-" + row.repetition}>
              <strong>
                {row.regression ? "Regression · " : ""}Case {row.case + 1},
                repetition {row.repetition + 1}
              </strong>{" "}
              · {row.baseline.reason} → {row.candidate.reason} ·{" "}
              {row.output_changed === null
                ? "Output unavailable"
                : row.output_changed
                  ? "Output changed"
                  : "Same output"}{" "}
              · Δ {row.latency_delta_ms} ms · Δ USD {row.cost_delta_usd}
            </p>
          ))}
        </>
      )}
    </details>
  );
}

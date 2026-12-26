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
              const fields = Object.fromEntries(new FormData(e.currentTarget));
              perform(async () => {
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
            <button disabled={pending}>Queue comparison</button>
          </form>
        </>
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

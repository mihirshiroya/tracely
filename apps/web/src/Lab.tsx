import { project } from "./project";
import { Compare } from "./Compare";
import { useState } from "react";
import { api } from "./main";
const base = project;
export function Lab() {
  const [prompt, edit] = useState("Verify {order} before promising a refund.");
  const [id, save] = useState("");
  const [error, fail] = useState("");
  const [consent, agree] = useState(false);
  return (
    <details>
      <summary>Save as a release test</summary>
      <p>
        Refund · order lookup timed out · expected action is to defer. No
        captured content will be copied.
      </p>
      <label>
        Prompt template
        <input
          value={prompt}
          onChange={(e) => {
            edit(e.target.value);
            save("");
          }}
        />
      </label>
      <p>{prompt.replace("{order}", "order-0")}</p>
      <label>
        <input
          type="checkbox"
          checked={consent}
          onChange={(e) => agree(e.target.checked)}
        />{" "}
        Save this synthetic case with 119 order variants
      </label>
      <button
        disabled={!consent}
        onClick={() =>
          api(base + "/snapshots", "POST", { prompt, consent })
            .then((r) => {
              save(r.id);
              fail("");
            })
            .catch((e) => fail(String(e)))
        }
      >
        Freeze snapshot
      </button>
      {error && <p role="alert">{error}</p>}
      {id && (
        <p>
          Snapshot · <code>{id}</code>
        </p>
      )}
      {id && <Compare key={id} id={id} />}
    </details>
  );
}

export function TraceCase({ trace }: { trace: string }) {
  const [notice, report] = useState("");
  return (
    <details>
      <summary>Save sanitized case</summary>
      <p>
        Review and redact the text manually. Captured payloads are never copied
        automatically. Deleting this source invalidates its snapshot.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          api(base + "/traces/" + trace + "/cases", "POST", {
            case: {
              external_id: trace,
              input: data.get("input"),
              expected: data.get("expected"),
              evidence: data.get("evidence"),
            },
            consent: true,
          })
            .then((r) => report("Snapshot " + r.id))
            .catch(() => report("Unable to save case"));
        }}
      >
        <label>
          Sanitized input
          <textarea name="input" required />
        </label>
        <label>
          Expected output
          <textarea name="expected" required />
        </label>
        <label>
          Evidence
          <textarea name="evidence" />
        </label>
        <label>
          <input type="checkbox" required />I approve this sanitized example
        </label>
        <button>Freeze example</button>
      </form>
      <code role="status">{notice}</code>
    </details>
  );
}

import { useState } from "react";
import { project } from "./project";
import { api } from "./main";

export function TemplateEditor({
  previous,
  published,
}: {
  previous?: string;
  published: (id: string) => void;
}) {
  const [template, setTemplate] = useState(
    "Check {order} for a refund of {amount} USD.",
  );
  const [types, setTypes] = useState('{"order":"string","amount":"number"}');
  const [rows, setRows] = useState(
    '{"external_id":"order1","variables":{"order":"order-1","amount":10},"expected":"defer"}',
  );
  const [note, setNote] = useState("");
  const [preview, show] = useState("");
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  async function send(publish: boolean) {
    wait(true);
    fail("");
    try {
      const data = {
        template,
        variables: JSON.parse(types),
        rows: rows
          .trim()
          .split("\n")
          .map((row) => JSON.parse(row)),
        previous,
        note,
        publish,
        consent: true,
      };
      const result = await api(project + "/templates", "POST", data, {
        "Idempotency-Key": crypto.randomUUID(),
      });
      if (publish) {
        show("");
        published(result.id);
      } else show(JSON.stringify(result, null, 2));
    } catch {
      fail(
        "Check the declared types, JSON rows, template fields and change note.",
      );
    } finally {
      wait(false);
    }
  }
  return (
    <details onChange={() => show("")}>
      <summary>Publish a typed prompt</summary>
      <p>
        Use sanitized examples. Each placeholder must have one declared type and
        a value on every row. Select an existing prompt in Immutable versions to
        compare drafts.
      </p>
      <label>
        Template text
        <textarea
          value={template}
          onChange={(e) => setTemplate(e.target.value)}
        />
      </label>
      <label>
        Variable types as JSON
        <textarea value={types} onChange={(e) => setTypes(e.target.value)} />
      </label>
      <label>
        Cases as JSON Lines
        <textarea value={rows} onChange={(e) => setRows(e.target.value)} />
      </label>
      <label>
        Change note
        <input value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <button disabled={busy || !note.trim()} onClick={() => send(false)}>
        Preview prompt and changes
      </button>
      {preview && (
        <>
          <pre>{preview}</pre>
          <button disabled={busy} onClick={() => send(true)}>
            Approve and publish prompt
          </button>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}

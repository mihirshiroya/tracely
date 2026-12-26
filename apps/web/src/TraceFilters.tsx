export const criteria = [
  "trace_id",
  "thread_ref",
  "workflow",
  "version",
  "tool",
  "model",
  "tag",
  "latency",
  "minimum_usd",
  "status",
  "score_below",
];
export function TraceFilters({
  params,
  apply,
  review,
}: {
  params: URLSearchParams;
  apply: (p: URLSearchParams) => void;
  review: boolean;
}) {
  const fields = [
    ["trace_id", "Trace ID"],
    ["thread_ref", "Thread reference"],
    ["workflow", "Workflow"],
    ["version", "Release SHA prefix"],
    ["tool", "Tool name"],
    ["model", "Model name"],
  ];
  return (
    <details>
      <summary>Advanced trace filters</summary>
      <form
        key={params.toString()}
        onSubmit={(e) => {
          e.preventDefault();
          const next = new URLSearchParams(params);
          next.delete("trace");
          for (const [k, v] of new FormData(e.currentTarget)) {
            if (v) next.set(k, String(v));
            else next.delete(k);
          }
          apply(next);
        }}
      >
        <div className="tools">
          {fields.map(([k, title]) => (
            <label key={k}>
              {title}
              <input name={k} defaultValue={params.get(k) ?? ""} />
            </label>
          ))}
          <label>
            Trace tag
            <select name="tag" defaultValue={params.get("tag") ?? ""}>
              <option value="">Any tag</option>
              {[
                "refund",
                "support",
                "checkout",
                "billing",
                "search",
                "test",
              ].map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </label>
          <label>
            Root status
            <select name="status" defaultValue={params.get("status") ?? ""}>
              <option value="">Any status</option>
              {[
                "running",
                "success",
                "error",
                "timeout",
                "canceled",
                "incomplete",
              ].map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </label>
          <label>
            Minimum duration in ms
            <input
              type="number"
              min="0"
              name="latency"
              defaultValue={params.get("latency") ?? ""}
            />
          </label>
          <label>
            Minimum total USD
            <input
              type="number"
              step="any"
              min="0"
              name="minimum_usd"
              defaultValue={params.get("minimum_usd") ?? ""}
            />
          </label>
          {review && (
            <label>
              Advisory score below
              <input
                type="number"
                step="any"
                min="0"
                max="1"
                name="score_below"
                defaultValue={params.get("score_below") ?? ""}
              />
            </label>
          )}
        </div>
        <button>Apply trace filters</button>
        <button type="button" onClick={() => apply(new URLSearchParams())}>
          Clear all filters
        </button>
      </form>
    </details>
  );
}

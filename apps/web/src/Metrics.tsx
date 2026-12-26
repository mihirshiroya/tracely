import { useQuery } from "@tanstack/react-query";
import { api } from "./main";
export function Metrics({ filter }: { filter: (v: string) => void }) {
  const result = useQuery({
    queryKey: ["metrics"],
    queryFn: () => api("/v1/projects/demo/metrics"),
    refetchInterval: 15000,
  });
  if (result.isError) return <p role="alert">Metrics unavailable</p>;
  return (
    <>
      {["demo", "development"].map((scope) => {
        const m = result.data?.[scope];
        if (!m) return null;
        return (
          <div key={scope} className="tools">
            <button onClick={() => filter(scope)}>
              {scope} · {m.volume} requests
            </button>
            <span>
              Errors{" "}
              {m.error_rate === null
                ? "—"
                : (100 * m.error_rate).toFixed(1) + "%"}
            </span>
            <span>Tool failures {m.tool_failures}</span>
            <span>
              p50 / 95 / 99 · {m.p50 ?? "—"} / {m.p95 ?? "—"} / {m.p99 ?? "—"}{" "}
              ms ({m.samples})
            </span>
            <b>{m.usd ? "$" + m.usd : "Cost unknown"}</b>
          </div>
        );
      })}
      <small>
        Latest 100 development roots · Fixture pricing · Groundedness not
        evaluated
      </small>
    </>
  );
}

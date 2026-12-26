import { lazy, Suspense } from "react";
const Trend = lazy(() => import("./Trend"));
import { project } from "./project";
import { useQuery } from "@tanstack/react-query";
import { api } from "./main";
export function Metrics({
  filter,
  onWindow,
  hours,
}: {
  hours: number;
  onWindow: (start: string, end: string) => void;
  filter: (v: string) => void;
}) {
  const result = useQuery({
    queryKey: ["metrics", hours],
    queryFn: () =>
      api(
        project +
          "/metrics?start=" +
          new Date(Date.now() - hours * 3600000).toISOString(),
      ),
    refetchInterval: 15000,
  });
  const environment =
    Object.keys(result.data ?? {}).find((k) => k !== "demo") ?? "development";
  if (result.isError) return <p role="alert">Metrics unavailable</p>;
  return (
    <>
      {["demo", environment].map((scope) => {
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
            {m.previous && <span>Previous · {m.previous.volume} requests</span>}
            <span>Tool failures {m.tool_failures}</span>
            <span>
              p50 / 95 / 99 · {m.p50 ?? "—"} / {m.p95 ?? "—"} / {m.p99 ?? "—"}{" "}
              ms ({m.samples})
            </span>
            <b>{m.usd ? "$" + m.usd : "Cost unknown"}</b>
          </div>
        );
      })}
      {result.data?.[environment]?.series && (
        <Suspense fallback={<p>Loading chart…</p>}>
          <Trend
            environment={environment}
            series={result.data[environment].series}
            onWindow={onWindow}
          />
        </Suspense>
      )}
      <small>
        {environment} roots by start time · Effective rates · Review results are
        advisory
      </small>
    </>
  );
}

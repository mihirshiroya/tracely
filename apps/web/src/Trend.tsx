import { useEffect, useRef } from "react";
import { init, use } from "echarts/core";
import { BarChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
use([BarChart, GridComponent, TooltipComponent, SVGRenderer]);
type Bucket = { start: string; end: string; volume: number };
export default function Trend({
  environment,
  series,
  onWindow,
}: {
  environment: string;
  series: Bucket[];
  onWindow: (start: string, end: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const select = useRef(onWindow);
  select.current = onWindow;
  useEffect(() => {
    const el = ref.current!;
    const chart = init(el, undefined, { renderer: "svg" });
    chart.setOption({
      animation: false,
      grid: { top: 12, bottom: 32, left: 48, right: 16 },
      tooltip: { trigger: "axis", renderMode: "richText" },
      xAxis: {
        type: "category",
        data: series.map((s) => s.start.replace("T", " ").slice(5, 16)),
      },
      yAxis: { type: "value", minInterval: 1 },
      series: [
        {
          type: "bar",
          name: "Requests",
          color: "#196b82",
          data: series.map((s) => s.volume),
        },
      ],
    });
    chart.on("click", (p) => {
      const b = series[p.dataIndex];
      if (b) select.current(b.start, b.end);
    });
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(el);
    return () => {
      resize.disconnect();
      chart.dispose();
    };
  }, [series]);
  return (
    <section>
      <h2>
        {environment[0].toUpperCase() + environment.slice(1)} volume · UTC
      </h2>
      <div ref={ref} aria-hidden="true" style={{ height: 158 }} />
      <details>
        <summary>Filter by interval</summary>
        {series.map((s) => (
          <button key={s.start} onClick={() => onWindow(s.start, s.end)}>
            {s.start.replace("T", " ").slice(0, 16)} · {s.volume} requests
          </button>
        ))}
      </details>
    </section>
  );
}

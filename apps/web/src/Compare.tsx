import { project } from "./project";
import { useState } from "react";
import { api } from "./main";
type Result = {
  gate: { decision: string; reason: string; regressions?: number[] };
  id: string;
  candidate: string;
  scores: Record<string, number>;
  trials: {
    case: number;
    variant: string;
    repetition: number;
    output: string;
    passed: boolean;
  }[];
};
export function Compare({ id }: { id: string }) {
  const [result, show] = useState<Result>();
  const [error, fail] = useState("");
  return (
    <section>
      <h3>Compare simulated releases</h3>
      <p>
        120 synthetic orders × 2 versions × 3 repetitions. Deterministic fixture
        outputs, no paid calls.
      </p>
      {["broken", "fixed"].map((v) => (
        <button
          key={v}
          onClick={() =>
            api(project + "/snapshots/" + id + "/runs/" + v, "POST")
              .then((r) => {
                show(r);
                fail("");
              })
              .catch((e) => fail(String(e)))
          }
        >
          Run {v} candidate
        </button>
      ))}
      {error && <p role="alert">{error}</p>}
      {result && (
        <>
          <h3 role="status">Gate · {result.gate.decision}</h3>
          <p>
            {result.gate.reason} · Regressions{" "}
            {result.gate.regressions?.join(", ") || "none"}
          </p>
          <p>
            Baseline {result.scores.baseline}/120 · {result.candidate}{" "}
            {result.scores[result.candidate]}/120
          </p>
          <details>
            <summary>Failed candidate cases</summary>
            {result.trials
              .filter(
                (t) =>
                  t.variant === result.candidate && !t.passed && !t.repetition,
              )
              .map((t) => (
                <p key={t.case}>
                  Order {t.case} · {t.output} instead of defer
                </p>
              ))}
          </details>
        </>
      )}
    </section>
  );
}

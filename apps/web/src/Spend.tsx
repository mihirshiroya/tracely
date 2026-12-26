import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { project } from "./project";
import { api } from "./main";
type Group = {
  name: string;
  estimated: string;
  reported: string;
  fees: string;
  unpriced: number;
  attempts: number;
};
export function Spend() {
  const [dimension, select] = useState("model");
  const [enabled, open] = useState(false);
  const { data, isError } = useQuery({
    queryKey: ["spend", project, dimension],
    enabled,
    queryFn: () => api(project + "/spend?dimension=" + dimension),
  });
  return (
    <details onToggle={(e) => open(e.currentTarget.open)}>
      <summary>Cost breakdown · Last 24 hours</summary>
      <label>
        Group spend by
        <select value={dimension} onChange={(e) => select(e.target.value)}>
          {["model", "provider", "prompt", "environment", "workflow"].map(
            (v) => (
              <option key={v}>{v}</option>
            ),
          )}
        </select>
      </label>
      {isError ? (
        <p>Cost breakdown unavailable</p>
      ) : !data ? (
        <p>Loading…</p>
      ) : (
        <>
          {data.groups.length === 0 ? (
            <p>No billable attempts</p>
          ) : (
            data.groups.map((g: Group) => (
              <p key={g.name}>
                <strong>{g.name}</strong> · {g.attempts - g.unpriced}/
                {g.attempts} priced · USD {g.estimated} estimated · USD{" "}
                {g.reported} reported · USD {g.fees} fees
              </p>
            ))
          )}
          <p>
            Customer runs · USD {data.runner_usd} across {data.runner_trials}{" "}
            submitted trials. Local advisory evaluation has no provider fees.
          </p>
        </>
      )}
    </details>
  );
}

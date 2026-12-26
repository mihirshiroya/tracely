import { project } from "./project";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "./main";
export function Review() {
  const url = project + "/review";
  const { data, isError } = useQuery({
    queryKey: ["review"],
    queryFn: () => api(url),
  });
  const [answer, set] = useState("");
  if (!data) return <p>{isError ? "Review unavailable" : "Loading review…"}</p>;
  return (
    <details>
      <summary className="bad">
        {data.unsupported} unsupported claim · fixture review
      </summary>
      <p>{data.claim}</p>
      <p>Policy · {data.evidence.policy}</p>
      <p>The lookup timed out. Order confirmation is missing.</p>
      {["confirm", "overturn", "abstain"].map((d) => (
        <button
          key={d}
          onClick={() =>
            api(url + "/" + d, "POST")
              .then((r) => set("Saved · " + r.decision))
              .catch(() => set("Unable to save"))
          }
        >
          {d}
        </button>
      ))}
      <p role="status">{answer}</p>
    </details>
  );
}

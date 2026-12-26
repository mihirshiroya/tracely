import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "./main";

type Key = { prefix: string; active: boolean; expires: string; scope: string };
type Summary = {
  name: string;
  traffic: string;
  volume: number;
  retries: number;
  p95: number | null;
  error_rate: number | null;
  usd: string | null;
};
export function Operations({
  admin,
  issued,
}: {
  admin: boolean;
  issued: (key: string) => void;
}) {
  const [error, setError] = useState("");
  const base = "/v1/projects/demo/";
  const query = useQuery({
    queryKey: ["operations", admin],
    refetchInterval: 30000,
    queryFn: async () => {
      const paths = [
        "tools",
        "models",
        "incidents",
        ...(admin ? ["keys", "queue", "audit"] : []),
      ];
      return Object.fromEntries(
        await Promise.all(
          paths.map(async (path) => [path, await api(base + path)]),
        ),
      );
    },
  });
  async function change(prefix: string, action: string) {
    try {
      const next = await api(
        base + "keys/" + prefix + (action === "rotate" ? "/rotate" : ""),
        action === "rotate" ? "POST" : "DELETE",
      );
      issued(next?.key || "");
      await query.refetch();
      setError("");
    } catch (e) {
      setError(String(e));
    }
  }
  const d = query.data;
  return (
    <details>
      <summary>
        Models, tools and incidents{admin ? " · Administration" : ""}
      </summary>
      {query.isError ? (
        <p role="alert">Unable to fetch workspace activity.</p>
      ) : !d ? (
        <p>Loading…</p>
      ) : (
        <>
          <button onClick={() => query.refetch()}>Reload activity</button>
          {["models", "tools"].map((k) => (
            <div key={k}>
              <h3>{k === "tools" ? "Tools" : "Models"}</h3>
              {d[k].length === 0
                ? "No observations"
                : d[k].map((r: Summary) => (
                    <p key={r.traffic + r.name}>
                      {r.traffic} · {r.name} · {r.volume} attempts · {r.retries}{" "}
                      retries ·{" "}
                      {r.error_rate === null
                        ? "Unknown failure rate"
                        : (100 * r.error_rate).toFixed(1) + "% failed"}{" "}
                      · p95 {r.p95 ?? "—"} ms ·{" "}
                      {r.usd ? "$" + r.usd : "Unknown cost"}
                    </p>
                  ))}
            </div>
          ))}
          <h3>Incident history</h3>
          {d.incidents.length === 0
            ? "No transitions"
            : d.incidents.map(([t, s]: string[]) => (
                <p key={t}>
                  {t} · {s}
                </p>
              ))}
          {admin && (
            <>
              <h3>Processing</h3>
              <p>
                {d.queue.pending} pending · {d.queue.dead} dead letters · oldest{" "}
                {d.queue.oldest_seconds ?? "—"} s
              </p>
              <a href="/api/v1/projects/demo/export" download="metadata.json">
                Download trace metadata
              </a>
              <h3>Active keys</h3>
              {error && <p role="alert">{error}</p>}
              {d.keys
                .filter((k: Key) => k.active)
                .map((k: Key) => (
                  <div key={k.prefix}>
                    <code>{k.prefix}</code> · {k.scope} · expires{" "}
                    {k.expires.slice(0, 10)}
                    <button onClick={() => change(k.prefix, "rotate")}>
                      Rotate
                    </button>
                    <button onClick={() => change(k.prefix, "revoke")}>
                      Revoke key
                    </button>
                  </div>
                ))}
              <details>
                <summary>Audit log</summary>
                {d.audit.map(([t, a, s]: string[], i: number) => (
                  <p key={i}>
                    {t} · {a} · {s}
                  </p>
                ))}
              </details>
            </>
          )}
        </>
      )}
    </details>
  );
}

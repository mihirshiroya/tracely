import { Review } from "./Review";
import { Lab } from "./Lab";
import { Metrics } from "./Metrics";
import { useState } from "react";
import { createRoot } from "react-dom/client";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import { BrowserRouter, Link, useSearchParams } from "react-router-dom";
import "./style.css";

export async function api(path: string, method = "GET", body?: unknown) {
  const r = await fetch("/api" + path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok)
    throw Error(
      r.status === 403 ? "Access denied" : "Request failed (" + r.status + ")",
    );
  return r.json();
}
type Span = {
  name: string;
  kind: string;
  duration_ms: number | null;
  status: string;
  offset_ms: number;
};
type Trace = Span & { id: string; traffic: string; spans: Span[] };
const cache = new QueryClient();
const project = "/v1/projects/demo";
const duration = (n: number | null) => (n === null ? "Unknown" : n + " ms");
function App() {
  const [params, set] = useSearchParams();
  const [role, change] = useState("");
  const [error, fail] = useState("");
  const [key, show] = useState("");
  const data = useQuery<Trace[]>({
    queryKey: ["traces", role],
    enabled: !!role,
    queryFn: () => api(project + "/traces"),
    refetchInterval: 15000,
  });
  const filter = params.get("q") || "";
  const rows = (data.data || []).filter(
    (t) =>
      JSON.stringify(t).toLowerCase().includes(filter.toLowerCase()) &&
      (!params.has("errors") ||
        [t, ...t.spans].some((s) => ["timeout", "error"].includes(s.status))),
  );
  const trace = rows.find((t) => t.id === params.get("trace")) || rows[0];
  function update(k: string, v: string) {
    if (v) params.set(k, v);
    else params.delete(k);
    set(params, { replace: true });
  }
  async function session(r: string) {
    try {
      await api(r ? "/dev/login/" + r : "/logout", "POST");
      cache.clear();
      show("");
      change(r);
      fail("");
    } catch (e) {
      fail(String(e));
    }
  }
  return (
    <>
      <header>
        <strong>◈ Tracely</strong>
        <span>Sandbox / Support</span>
        <small>Local demo</small>
        {role && <button onClick={() => session("")}>{role} · Sign out</button>}
      </header>
      <main>
        {error && <p role="alert">{error}</p>}
        {!role ? (
          <section>
            <small>DEVELOPMENT WORKSPACE</small>
            <h1>Explore a support request</h1>
            <p>
              Follow a successful response back to a failed order lookup. Choose
              a synthetic role.
            </p>
            {["admin", "engineer", "reviewer", "viewer"].map((r) => (
              <button key={r} onClick={() => session(r)}>
                Enter as {r}
              </button>
            ))}
          </section>
        ) : (
          <>
            <h1>Trace explorer</h1>
            <Metrics
              filter={(v) => {
                set({ q: v });
              }}
            />
            {role === "admin" && (
              <details>
                <summary>Connect Python SDK</summary>
                <p>Development · ingest only · expires in 30 days</p>
                <button
                  onClick={() =>
                    api(project + "/keys", "POST")
                      .then((r) => show(r.key))
                      .catch((e) => fail(String(e)))
                  }
                >
                  Create ingest key
                </button>
                {key && (
                  <>
                    <p>Copy now and set TRACELY_KEY locally</p>
                    <code>{key}</code>
                    <p>.venv/bin/python -m examples.support custom</p>
                    <button
                      onClick={() =>
                        api(project + "/keys/" + key.split(".")[0], "DELETE")
                          .then(() => show(""))
                          .catch((e) => fail(String(e)))
                      }
                    >
                      Revoke
                    </button>
                  </>
                )}
              </details>
            )}
            <div className="tools">
              <input
                aria-label="Search"
                placeholder="Search traces or tools"
                value={filter}
                onChange={(e) => update("q", e.target.value)}
              />
              <button
                aria-pressed={params.has("errors")}
                onClick={() =>
                  update("errors", params.has("errors") ? "" : "1")
                }
              >
                Errors & timeouts
              </button>
              <button onClick={() => data.refetch()}>Refresh</button>
            </div>
            {data.isError ? (
              <p role="alert">{data.error.message}</p>
            ) : data.isPending ? (
              <p>Loading…</p>
            ) : !trace ? (
              <p>No matching requests.</p>
            ) : (
              <div className="grid">
                <section>
                  <small>REQUESTS · {rows.length}</small>
                  {rows.map((t) => (
                    <Link
                      key={t.id}
                      className={t === trace ? "selected" : ""}
                      to={
                        "?" +
                        new URLSearchParams([
                          ...Array.from(params).filter(([k]) => k !== "trace"),
                          ["trace", t.id],
                        ])
                      }
                    >
                      {t.name} · {duration(t.duration_ms)}
                      <br />
                      <small>
                        {t.traffic} / {t.status}
                      </small>
                    </Link>
                  ))}
                </section>
                <section>
                  <small>WORKFLOW · {trace.status}</small>
                  <h2>{trace.name}</h2>
                  <code>{trace.id}</code>
                  {trace.id === "refund" &&
                    ["engineer", "admin"].includes(role) && <Lab />}
                  {trace.id === "refund" && role !== "viewer" && <Review />}
                  <h3>Waterfall · {duration(trace.duration_ms)}</h3>
                  {trace.spans.map((s, i) => (
                    <details key={i}>
                      <summary>
                        {s.name} · {duration(s.duration_ms)}{" "}
                        <b className={s.status === "success" ? "ok" : "bad"}>
                          {s.status}
                        </b>
                        <div className="rail">
                          <div
                            className={s.status === "success" ? "good" : "warn"}
                            style={{
                              marginLeft:
                                (100 * s.offset_ms) / (trace.duration_ms || 1) +
                                "%",
                              width:
                                (100 * (s.duration_ms || 0)) /
                                  (trace.duration_ms || 1) +
                                "%",
                            }}
                          />
                        </div>
                      </summary>
                      <p>
                        {s.kind} · Started at +{s.offset_ms} ms · Content
                        capture disabled
                      </p>
                    </details>
                  ))}
                </section>
              </div>
            )}
          </>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={cache}>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </QueryClientProvider>,
);

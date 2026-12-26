import { Releases } from "./Releases";
import { Operations } from "./Operations";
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

export async function api(
  path: string,
  method = "GET",
  body?: unknown,
  headers: Record<string, string> = {},
) {
  const r = await fetch("/api" + path, {
    method,
    headers: { "Content-Type": "application/json", ...headers },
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
  relationship?: string;
  attempt_usd?: string;
  attempt?: number;
  first_token_ms?: number;
};
type Trace = Span & {
  started?: string;
  usd?: string;
  priced?: number;
  billable?: number;
  partial_usd?: string;
  id: string;
  traffic: string;
  spans: Span[];
};
const cache = new QueryClient();
const project = "/v1/projects/demo";
const duration = (n: number | null) => (n === null ? "Unknown" : n + " ms");
function App() {
  const [params, set] = useSearchParams();
  const [role, change] = useState("");
  const [error, fail] = useState("");
  const [scope, choose] = useState("ingest");
  const [key, show] = useState("");
  const [page, seek] = useState("");
  const [hours, range] = useState(24);
  const data = useQuery<Trace[]>({
    queryKey: ["traces", role, page, hours],
    enabled: !!role,
    queryFn: () =>
      api(
        project +
          "/traces?start=" +
          new Date(Date.now() - hours * 3600000).toISOString() +
          page,
      ),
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
      seek("");
      set({});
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
            <label>
              UTC window{" "}
              <select
                value={hours}
                onChange={(e) => {
                  range(Number(e.target.value));
                  seek("");
                }}
              >
                {[1, 6, 24, 168, 720].map((h) => (
                  <option key={h} value={h}>
                    {h} hours
                  </option>
                ))}
              </select>
            </label>
            <Metrics
              hours={hours}
              filter={(v) => {
                set({ q: v });
              }}
            />
            {["engineer", "admin"].includes(role) && (
              <Releases admin={role === "admin"} />
            )}
            <Operations
              admin={role === "admin"}
              issued={(k) => {
                show(k);
                document.querySelector("details#sdk")?.setAttribute("open", "");
              }}
            />
            {role === "admin" && (
              <details id="sdk">
                <summary>Connect Python SDK</summary>
                <p>Development · expires in 30 days</p>
                <select
                  aria-label="Key scope"
                  value={scope}
                  onChange={(e) => {
                    choose(e.target.value);
                    show("");
                  }}
                >
                  {["ingest", "runner", "ci", "prompt"].map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
                <button
                  onClick={() =>
                    api(project + "/keys?scope=" + scope, "POST")
                      .then((r) => show(r.key))
                      .catch((e) => fail(String(e)))
                  }
                >
                  Create {scope} key
                </button>
                {key && (
                  <>
                    <p>Copy now and store privately</p>
                    <code>{key}</code>
                    {scope === "ingest" && (
                      <p>
                        Set TRACELY_KEY locally and run .venv/bin/python -m
                        examples.support custom
                      </p>
                    )}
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
              <button onClick={() => cache.invalidateQueries()}>Refresh</button>
              {page && <button onClick={() => seek("")}>Newest</button>}
              {(data.data?.filter((t) => t.started).length || 0) >= 100 && (
                <button
                  onClick={() => {
                    const t = data.data!.at(-1)!;
                    seek(
                      "&before=" +
                        encodeURIComponent(t.started!) +
                        "&cursor=" +
                        t.id,
                    );
                  }}
                >
                  Older requests
                </button>
              )}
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
                  {trace.started && (
                    <p>
                      {trace.started} ·{" "}
                      {trace.usd
                        ? "$" + trace.usd
                        : trace.partial_usd
                          ? "Partial $" + trace.partial_usd
                          : "Unknown cost"}{" "}
                      · {trace.priced}/{trace.billable} priced
                    </p>
                  )}
                  {trace.traffic === "development" && role === "admin" && (
                    <button
                      onClick={async () => {
                        if (confirm("Permanently delete this trace?")) {
                          try {
                            await api(
                              project + "/traces/" + trace.id,
                              "DELETE",
                            );
                            await cache.invalidateQueries();
                          } catch (e) {
                            fail(String(e));
                          }
                        }
                      }}
                    >
                      Delete trace
                    </button>
                  )}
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
                        {s.relationship && <b>{s.relationship}</b>}
                        {s.attempt_usd && <span>USD {s.attempt_usd} · </span>}
                        {s.first_token_ms != null && (
                          <span>First token {s.first_token_ms} ms · </span>
                        )}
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

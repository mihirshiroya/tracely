import { TraceFilters, criteria } from "./TraceFilters";
import { Sampling } from "./Settings";
import { Settings, Payload } from "./Settings";
import { selected, project, switchProject } from "./project";
import { Releases } from "./Releases";
import { Operations } from "./Operations";
import { Review } from "./Review";
import { Lab, TraceCase } from "./Lab";
import { Metrics } from "./Metrics";
import { useState, useEffect } from "react";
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
  id: string;
  captured?: boolean;
  name: string;
  kind: string;
  duration_ms: number | null;
  status: string;
  offset_ms: number;
  relationship?: string;
  prompt_snapshot?: string;
  release_sha?: string;
  price_source?: string;
  attempt_usd?: string;
  attempt?: number;
  graph_step?: number;
  thread_ref?: string;
  checkpoint_ref?: string;
  node_ref?: string;
  links?: string[];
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
type Session = {
  subject: string | null;
  invitations: [string, string][];
  managed: boolean;
  local: boolean;
  projects: {
    id: string;
    organization: string;
    role: string;
    environment: string;
    group: string;
    owner: boolean;
  }[];
};
const duration = (n: number | null) => (n === null ? "Unknown" : n + " ms");
function App() {
  const [params, set] = useSearchParams();
  const account = useQuery<Session>({
    queryKey: ["session"],
    queryFn: () => api("/session"),
    retry: false,
    refetchOnWindowFocus: false,
  });
  const active = account.data?.projects.find((p) => p.id === selected);
  useEffect(() => {
    if (active) sessionStorage.setItem("project", active.id);
  }, [active]);
  const role = active?.role || "";
  const [name, rename] = useState("");
  const [error, fail] = useState("");
  const [scope, choose] = useState("ingest");
  const [key, show] = useState("");
  const [page, seek] = useState("");
  const [hours, range] = useState(24);
  const slice =
    params.get("from") && params.get("until")
      ? new URLSearchParams({
          start: params.get("from")!,
          end: params.get("until")!,
        }).toString()
      : "";
  const advanced = new URLSearchParams(
    Array.from(params).filter(([k]) => criteria.includes(k)),
  ).toString();
  const data = useQuery<Trace[]>({
    queryKey: ["traces", role, page, hours, slice, advanced],
    enabled: !!role,
    queryFn: () =>
      api(
        project +
          "/traces?" +
          (slice ||
            "start=" + new Date(Date.now() - hours * 3600000).toISOString()) +
          page +
          "&" +
          advanced,
      ),
    refetchInterval: 15000,
  });
  const filter = params.get("q") || "";
  const rows = (data.data || []).filter(
    (t) =>
      (!slice || t.traffic !== "demo") &&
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
      switchProject("demo");
      fail("");
    } catch (e) {
      fail(String(e));
    }
  }
  return (
    <>
      <header>
        <strong>◈ Tracely</strong>
        {active && (
          <>
            <span>{active.organization}</span>
            <select
              aria-label="Environment"
              value={active.id}
              onChange={(e) => switchProject(e.target.value)}
            >
              {account.data?.projects
                .filter((p) => p.group === active.group)
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.environment}
                  </option>
                ))}
            </select>
          </>
        )}
        {!!account.data?.projects.length && (
          <select
            aria-label="Project"
            value={active?.id || ""}
            onChange={(e) => switchProject(e.target.value)}
          >
            {!active && (
              <option value="" disabled>
                Select project
              </option>
            )}
            {account.data.projects.map((p) => (
              <option value={p.id} key={p.id}>
                {p.group} · {p.environment}
              </option>
            ))}
          </select>
        )}
        <small>
          {account.data?.managed ? "Managed identity" : "Local demo"}
        </small>
        {account.data?.subject && (
          <button onClick={() => session("")}>{role} · Sign out</button>
        )}
      </header>
      <main>
        {error && <p role="alert">{error}</p>}
        {account.data?.subject && (
          <details>
            <summary>Account ID</summary>
            <code>{account.data.subject}</code>
          </details>
        )}
        {account.data?.invitations.map(([id, r]) => (
          <button
            key={id}
            onClick={() =>
              api("/v1/invitations/" + id, "POST")
                .then(() => switchProject(id))
                .catch((e) => fail(String(e)))
            }
          >
            Accept {id} · {r}
          </button>
        ))}
        {account.isPending ? (
          <p>Checking session…</p>
        ) : account.isError ? (
          <button onClick={() => account.refetch()}>Retry session</button>
        ) : !active && account.data.projects.length ? (
          <p>Select a project above.</p>
        ) : !role && account.data.managed ? (
          <section>
            <h1>Sign in to Tracely</h1>
            <a href="/api/auth/login">Continue with your organization</a>
            <p>Access requires an assigned project.</p>
          </section>
        ) : !role && !account.data.local ? (
          <p>Login is not configured.</p>
        ) : !role ? (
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
            {role !== "viewer" && <Sampling />}
            {role === "admin" && <Settings />}
            {role === "admin" && active?.owner && (
              <details>
                <summary>Create project</summary>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    api(project + "/projects", "POST", { name })
                      .then((p) => switchProject(p.id))
                      .catch((e) => fail(String(e)));
                  }}
                >
                  <label>
                    Project name
                    <input
                      required
                      pattern="[a-z][a-z0-9\-]{2,48}"
                      value={name}
                      onChange={(e) => rename(e.target.value)}
                    />
                  </label>
                  <button>Create and switch</button>
                </form>
                {active?.environment === "development" && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      api(
                        project + "/environments",
                        "POST",
                        Object.fromEntries(new FormData(e.currentTarget)),
                      )
                        .then((p) => switchProject(p.id))
                        .catch((e) => fail(String(e)));
                    }}
                  >
                    <p>
                      Each environment has separate keys, membership, traces and
                      settings.
                    </p>
                    <label>
                      Environment ID
                      <input
                        name="name"
                        required
                        pattern="[a-z][a-z0-9\-]{2,48}"
                      />
                    </label>
                    <label>
                      New environment
                      <select name="environment">
                        <option>staging</option>
                        <option>production</option>
                      </select>
                    </label>
                    <button>Provision environment</button>
                  </form>
                )}
              </details>
            )}
            <label>
              UTC window{" "}
              <select
                value={hours}
                onChange={(e) => {
                  range(Number(e.target.value));
                  set({});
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
            {slice && (
              <button
                onClick={() => {
                  set({});
                  seek("");
                }}
              >
                Clear interval
              </button>
            )}
            <Metrics
              onWindow={(from, until) => {
                seek("");
                set({ from, until });
              }}
              hours={hours}
              filter={(v) => {
                seek("");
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
                <p>{active?.environment} · expires in 30 days</p>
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
                        Set TRACELY_KEY locally, then run{" "}
                        <code>.venv/bin/python -m tracely.verify</code>. For an
                        example run{" "}
                        <code>.venv/bin/python -m examples.support custom</code>
                        . Replace custom with langchain or langgraph for
                        framework integrations.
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
            <TraceFilters
              params={params}
              apply={(p) => {
                seek("");
                set(p);
              }}
              review={role !== "viewer"}
            />
            {data.dataUpdatedAt > 0 && (
              <small>
                Last refresh{" "}
                {new Date(data.dataUpdatedAt).toISOString().slice(11, 19)} UTC
              </small>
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
              <p role="alert">
                {data.error.message}{" "}
                <button onClick={() => data.refetch()}>
                  Retry trace query
                </button>
              </p>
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
                  {trace.traffic !== "demo" && role === "admin" && (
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
                  {trace.captured && role !== "viewer" && (
                    <Payload key={trace.id} trace={trace.id} span={trace.id} />
                  )}
                  {trace.traffic !== "demo" &&
                    ["engineer", "admin"].includes(role) && (
                      <TraceCase key={trace.id} trace={trace.id} />
                    )}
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
                        {s.attempt_usd && (
                          <span>
                            USD {s.attempt_usd} ({s.price_source ?? "fee"})
                            ·{" "}
                          </span>
                        )}
                        {s.first_token_ms != null && (
                          <span>First token {s.first_token_ms} ms · </span>
                        )}
                        {s.kind} · Started at +{s.offset_ms} ms ·{" "}
                        {s.captured
                          ? "Approved content"
                          : "Content capture disabled"}
                      </p>
                      {s.prompt_snapshot && (
                        <p>
                          Prompt snapshot <code>{s.prompt_snapshot}</code>
                        </p>
                      )}
                      {s.release_sha && (
                        <p>
                          Release <code>{s.release_sha}</code>
                        </p>
                      )}
                      {(s.node_ref || s.thread_ref || s.checkpoint_ref) && (
                        <p style={{ overflowWrap: "anywhere" }}>
                          {s.node_ref && (
                            <>
                              Node {s.node_ref} · Attempt {s.attempt ?? 1}{" "}
                            </>
                          )}
                          {s.graph_step != null && <>· Step {s.graph_step} </>}
                          {s.thread_ref && <>· Thread {s.thread_ref} </>}
                          {s.checkpoint_ref && (
                            <>· Checkpoint {s.checkpoint_ref}</>
                          )}
                        </p>
                      )}
                      {s.links?.map((id) => (
                        <p key={id}>Linked span {id}</p>
                      ))}
                      {s.captured && role !== "viewer" && (
                        <Payload
                          key={trace.id + s.id}
                          trace={trace.id}
                          span={s.id}
                        />
                      )}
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

# Implementation status

The uploaded guide defines the scope. Each row points to an implementation increment. A commit does not certify that the entire step passed its release gate.

| Step | Commit | Local evidence and outstanding work |
|---|---|---|
| 1 | `4bb5870` | [bootstrap Tracely with PostgreSQL, Compose, typed client and refund fixture](evidence/step-01.md) |
| 2 | `fd853b4` | [add local sessions, project roles, audit isolation and scoped ingest keys](evidence/step-02.md) |
| 3 | `bd31608` | [persist sanitized batches with receipts, limits and replay protection](evidence/step-03.md) |
| 4 | `0a00cc1` | [lease and normalize revisioned spans atomically](evidence/step-04.md) |
| 5 | `0ea5d17` | [add bounded Python exporter and context-aware instrumentation](evidence/step-05.md) |
| 6 | `6f4f04f` | [exercise the refund workflow in Python, LangChain and LangGraph](evidence/step-06.md) |
| 7 | `93a889c` | [connect the React trace explorer, key creation and waterfall](evidence/step-07.md) |
| 8 | `b1098a5` | [reconcile fixture cost and raw latency by traffic source](evidence/step-08.md) |
| 9 | `0f1c766` | [track local error incidents, retention, exports and deletion records](evidence/step-09.md) |
| 10 | `3cf914a` | [freeze synthetic refund cases with a restricted prompt template](evidence/step-10.md) |
| 11 | `c21b436` | [persist paired fake-provider trials and compare refund outcomes](evidence/step-11.md) |
| 12 | `ac70ae9` | [validate quoted evidence and record refund review decisions](evidence/step-12.md) |
| 13 | `82a76d9` | [enforce paired gate thresholds and expose a local CI check](evidence/step-13.md) |
| 14 | `c192365` | [restrict local containers and exercise the release journey in Chromium CI](evidence/step-14.md) |

## Verification at f65b9c6

- Repeated migrations and seeds twice on a fresh, isolated PostgreSQL 16 database. All 19 Python tests passed there and against the local stack.
- Ruff, mypy, TypeScript, one Vitest integration test and the Vite production build passed. Mypy uses its default coverage and does not check all untyped bodies.
- Chromium completed login, timeout inspection, claim review, snapshot creation, regression failure and passing fix.
- An SDK trace sent through the running API and worker appeared in the explorer. The temporary key was revoked.
- The local gate CLI returned 1 for broken and 0 for fixed. Hosted CI and deployment were not verified.

## Release constraints

Use synthetic data only. The demo selects roles locally. Managed identity, infrastructure, provider accounts, spending limits, encryption, retention commitments and human review remain unresolved. The local synchronous database layer and SQL migration runner still need conversion to the specified async SQLAlchemy and Alembic workflow. See individual evidence files for feature gaps.

## Follow-up implementation

- 04f945e added timed trace windows, pricing coverage, replay receipts, framework callbacks, key administration and SDK context propagation.
- c9b5cba added concurrent label promotion checks, case imports, customer-run experiments, CI polling, budget reservations and paired confidence intervals.
- The identity and privacy update adds optional OIDC, project switching and invitations, encrypted approved content, local sampling, notification history, Alembic migrations and an automated accessibility check. The sampler is a deterministic literal matcher. The async SQLAlchemy path covers readiness and tenant connection management. Existing handlers also use synchronous psycopg.

The original evidence describes earlier commits. Live cloud provider integration, real model dispatch and judge calibration, a managed secret store, environment-specific deployment, restore drills, full load qualification and independent signoffs remain outside the verified local workflow. Further engineering includes rate history and aggregate rebuilds, framework checkpoint handling, external-provider reconciliation, scheduling, organization lifecycle and a complete accessibility review.

The following update adds daily UTC partitions, interval drill-downs, separate cost, latency and tool-error incidents, trace-derived cases, restricted JSON Schema checks, approved budget increases and a clean pre-push check. Historical rows stay in the fallback partition on upgrade. A selected trace can be converted to a single-case snapshot for exploratory evaluation. Deletion invalidates that snapshot.

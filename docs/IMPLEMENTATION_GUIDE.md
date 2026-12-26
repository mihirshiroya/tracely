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

## Original release constraints at f65b9c6

Use synthetic data only. The demo selects roles locally. Managed identity, infrastructure, provider accounts, spending limits, encryption, retention commitments and human review remain unresolved. The local synchronous database layer and SQL migration runner still need conversion to the specified async SQLAlchemy and Alembic workflow. See individual evidence files for feature gaps.

## Follow-up implementation

- 04f945e added timed trace windows, pricing coverage, replay receipts, framework callbacks, key administration and SDK context propagation.
- c9b5cba added concurrent label promotion checks, case imports, customer-run experiments, CI polling, budget reservations and paired confidence intervals.
- The identity and privacy update adds optional OIDC, project switching and invitations, encrypted approved content, local sampling, notification history, Alembic migrations and an automated accessibility check. The sampler is a deterministic literal matcher. The async SQLAlchemy path covers readiness and tenant connection management. Existing handlers also use synchronous psycopg.

The step evidence files describe earlier commits. The following updates supersede their feature inventories.

The following update adds daily UTC partitions, interval drill-downs, separate cost, latency and tool-error incidents, trace-derived cases, restricted JSON Schema checks, approved budget increases and a clean pre-push check. Historical rows stay in the fallback partition on upgrade. A selected trace can be converted to a single-case snapshot for exploratory evaluation. Deletion invalidates that snapshot.

## Subsequent implementation and evidence

| Area | Implemented | Verification |
|---|---|---|
| Tenancy | Organization creation, separate owner and project administrator privileges, invitations, revocation and isolated development, staging and production IDs | tests/test_identity.py and tests/test_operations.py |
| Ingestion | Batch registration, idempotent receipts, scoped verification, independent maintenance, overdue queue alerts and audited replay | tests/test_ingest.py and tests/test_alerts.py |
| SDK | Time propagation, cancellation, streaming callbacks, repeated graph attempts, keyed correlation and drop accounting | tests/test_examples.py, tests/test_sdk.py and scripts/sdk_benchmark.py |
| Explorer | URL filters, environment switching, version references and trace inspection | tests/journey.py and tests/test_operations.py |
| Cost | Effective-dated rates, price source, dirty minute rebuilds, attempt and invocation summaries, reported charge precedence and spend grouping | tests/test_metrics.py and tests/test_monitoring.py |
| Privacy | Encrypted approved payloads, opt-out purge, metadata cleanup, provenance invalidation and independent review | tests/test_privacy.py and scripts/recovery.sh |
| Authoring | Typed scalar fields, previews, immutable rendered cases, imports, publication triggers and guarded promotions | tests/test_templates.py and tests/test_promotions.py |
| Runner | Provider adapters, daily limits, model pins, paired outputs compared by keyed fingerprints, administrative settlement and UTC scheduling | tests/test_providers.py, tests/test_operations.py and tests/test_schedule.py |
| Judgment | Local literal rubric, customer-side structured claims with excerpt verification, bounded repair, abstention and independent labels | tests/test_providers.py and tests/test_privacy.py |
| Gates | Minimum evidence, critical failures, paired bootstrap intervals, zero baselines, CI exit codes and promotion recheck | tests/test_gate.py and tests/test_templates.py |
| Operations | Checked-in schema comparison, Chromium, automated accessibility, Alembic upgrade and synthetic backup rehearsal | scripts/prepush.sh and .github/workflows/test.yml |

### Local evidence and limitations

- 4e19f04 and 359a176 passed hosted runs 51951295427 and 51951816920. The combined environment, privacy, performance, typed template and gate changes were tested at 03793fd, including 70 Python tests, the web test, the production build, the Chromium journey and an upgrade and restore rehearsal.
- In the simulated disconnected-exporter benchmark, 10,000 spans with a bounded queue of 128 took 109 microseconds each on average with allocation tracing enabled. Peak traced allocation was 101,618 bytes. The exporter dropped 9,871 events while blocked. This is a local stress observation.
- The logical restore rehearsal uses two synthetic traces, a previous schema, a fresh database and a newer deletion entry. It measures the rehearsal only. No managed backup retention, recovery point or service availability is guaranteed.
- Server-side automatic sampling uses exact excerpts. The separate model judge is advisory and requires a customer-side configuration. The 200 independently labeled examples per domain, held-out precision requirement and administrator approval remain outstanding. No real provider charges or customer records were used for verification.
- The app uses PostgreSQL isolation, Alembic and a combination of async SQLAlchemy and pooled psycopg. The explorer uses bounded keyset pages. Local environment IDs are separate data scopes, independent of cloud deployments.
- External work remains for staging ingress, managed identity and secrets, CDN and TLS, autoscaling, monitoring destinations, dependency and image review, live-provider interoperability, managed recovery, availability and full staging load qualification. Human accessibility, security, isolation and quality reviews and decisions on regions, export rights, retention and terms are required for launch. Keep demo role selection private and use synthetic data.

### Local synthetic qualification at 03793fd

The isolated Compose rehearsal used 20 spans per batch at approximately 4,097 bytes per span. At 50 spans/s it completed 3,000 spans in 59.75 seconds, with 142.61 ms p95 acknowledgment and 281.24 ms p95 database visibility. At 250 spans/s it completed 75,000 spans in 300.05 seconds, with 270.00 ms p95 acknowledgment and 409.17 ms p95 database visibility. Twenty concurrent requests for the 24-hour metrics endpoint measured 771.09 ms p95. This measures local API and database behavior. It does not establish staging availability, full-day sustained volume or browser rendering latency.

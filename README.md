# Tracely

Local synthetic development on Linux with Docker Compose v2, uv 0.13.9, Python 3.12.14, Node 24.22.3 and pnpm 11.25.0. Containers reuse the Linux dependencies mounted from the checkout.

Run `make setup && make migrate && make seed && make dev`. Open port 5173. API docs run on port 8000 at /docs. Use `make lint test` with the stack running. After API changes run `make generate`. Stop with `docker compose down`. Keep the generated .env with the local database volume.

## Try the refund journey

Use http://localhost:5173 on the development machine. Enter as admin, filter errors, inspect the order timeout, and open the unsupported claim. Confirm or overturn it. Expand **Save as a release test**, review the synthetic template, opt in and freeze it. Run the broken and fixed candidates. The fake provider simulates a regression on orders 6 through 11.

With Chromium installed, run `.venv/bin/python tests/journey.py`. Run `.venv/bin/python -m packages.runner.check fixed` for the passing fixture and replace fixed with broken for the expected exit code 1.

## Scope

This is a local synthetic prototype. Anyone with local access can assume any demo role. Do not expose it publicly or send customer data. See docs/evidence for limitations by step and infra/runbook.md for operations. The app does not call paid models. The fake comparisons demonstrate the gate logic and do not evaluate a custom prompt's quality.

See [implementation status](docs/IMPLEMENTATION_GUIDE.md) for the step commits and verification record.

## Customer-run evaluations

In the admin workspace, issue separate runner, CI, prompt and ingestion keys under **Connect Python SDK**. Use synthetic data. The development demo allows anyone on the machine to sign in as an admin.

1. Save a refund snapshot or preview CSV or JSONL rows under **Datasets, prompts and release checks**. Each case requires external_id, input and expected. JSONL also supports required_tools, forbidden_tools, ordered_tools, severity, evidence and split.
2. Select the immutable snapshot. Queue a comparison with two 40-character lowercase Git SHAs, a repetition count, a USD total budget and a per-trial maximum. Copy the run ID.
3. Call **packages.runner.customer.work** from a trusted local process. The server never receives the executable workflow. The callback receives the revision, input, recorded tool fixture and maximum USD charge as a string. Enforce this maximum before dispatch. Return output, tools in call order, USD as a string and optionally measured latency_ms and status. The server stores scores and timing without storing returned text.
4. Use the run ID to check completion in the web UI. Ambiguous dispatches retain their reservation. Reconcile these before retrying any charge. A synthetic comparison cannot authorize a production label.

Example local runner with a deterministic no-charge callback

```python
import os
import httpx
from packages.runner.customer import work

def example(revision, text, fixture, maximum):
    return {"output": "defer", "tools": [], "usd": "0"}

with httpx.Client(base_url="http://localhost:8000",
                  headers={"Authorization": "Bearer " + os.environ["TRACELY_RUNNER_KEY"]}) as client:
    print(work(client, os.environ["RUN_ID"], example))
```

For CI set TRACELY_CI_KEY, then run `.venv/bin/python -m packages.runner.ci manifest.json TRIGGER_UUID`. Supply a stable UUID per trigger. The manifest has snapshot, baseline, candidate, repetitions, budget and max_per_trial fields. The CLI prints the status endpoint and polls while a separate runner completes the work. Exit codes are 0 for pass, 1 for fail and 2 for inconclusive or unavailable. A zero cost baseline yields an inconclusive comparison.

## Identity and privacy

Development roles are available on loopback when OIDC_ISSUER is empty. To integrate an OIDC provider, set OIDC_ISSUER, OIDC_CLIENT_ID, OIDC_CLIENT_SECRET and PUBLIC_ORIGIN in deployment settings. Use HTTPS and register PUBLIC_ORIGIN followed by /api/auth/callback as the exact redirect. Proxy /api to the API with the prefix stripped. Setting an issuer disables demo login. After signing in, copy the account ID. A trusted database operator can set ADMIN_SUBJECT to that ID and run `make bootstrap-admin` to assign the initial workspace administrator. Other account IDs can be invited through project settings.

Run `make setup` before migration to initialize the local content encryption key. Keep CONTENT_KEY private. Losing this key prevents decryption. Content is off by default. Only pass pre-sanitized synthetic answer and evidence strings as approved_content to a monitored span after explicitly enabling capture. Automatic filtering is limited and cannot guarantee removal of arbitrary secrets. Access to payloads requires reviewer privileges and is audited. Disabling capture clears current payloads. The advisory sampler is separately opt-in and checks literal excerpts only. It never contacts a model or blocks deployment.

Delivery history is local by default. Optional environment configuration binds one project using ALERT_PROJECT. For a signed webhook set ALERT_WEBHOOK to a public HTTPS endpoint on port 443 and supply ALERT_SIGNING_KEY privately. Verify the X-Tracely-Signature HMAC-SHA256 hex digest over the raw body and deduplicate Idempotency-Key values. For SMTP over TLS configure SMTP_HOST, ALERT_FROM and ALERT_TO with optional SMTP_USER and SMTP_PASSWORD. A test notification uses configured channels.

## Database upgrades

`make migrate` runs Alembic. The baseline adopts the original numbered SQL ledger. Add subsequent revisions under packages/db/alembic/versions. The runtime role must be separate from the operator executing migrations. The local Compose database is for synthetic tests only.

## Before pushing

Commit locally, stop the development stack with `docker compose stop`, then run `scripts/prepush.sh` on Linux with Chromium installed. It builds an archive of HEAD in a temporary sibling directory, installs from both lockfiles, migrates a disposable PostgreSQL database, builds and tests the app, compares generated types, checks the gate and runs the Chromium journey including axe. It removes its own temporary files and volumes on exit. Run `make dev` to start your original stack again. Push only the checked commit and verify its GitHub Actions result.

## Recurring evaluations

An admin can select a frozen snapshot under **Datasets, prompts and release checks**, enable **Schedule recurring runs**, and set the first UTC time and hourly interval. Each run has its own budget. The worker checks once a minute. After downtime it combines missed ticks into one run and keeps the original cadence. Stopping a schedule leaves already queued runs intact. Deleting the source of a derived snapshot prevents further runs.

Use a runner-scoped client with `packages.runner.customer.work_pending(client, workflow)` to process a batch of available runs for that project. Only supply a trusted local workflow and allowlisted revisions. No customer code is uploaded or executed by the monitoring service.

### Framework correlation

The optional SDK callbacks are tested on Python 3.12 with langchain-core 1.9.6 and langgraph 1.3.6. Handlers sharing one Monitor deduplicate run IDs. Supply thread_id and checkpoint_id in callback metadata when available. The SDK exports keyed references for those fields and langgraph_node. References change when the ingestion key rotates. The trace detail view shows these references and langgraph_step.

For joins, supply tracely_links in callback metadata as a list of up to 32 predecessor run UUIDs. The SDK keeps the framework parent separately. A failed sibling followed by the same node in the same step and checkpoint is treated as a retry. This inference can be ambiguous for simultaneous failures of identical parallel branches.

### Project operations

Administrators can create an organization with an initial project, manage project roles, cancel invitations and remove members under Models, tools and incidents. A member cannot change their own role. For managed login, bootstrap the first administrator before creating projects.

Project rates are entered in USD per million tokens. Each immutable version is valid from its UTC effective time to the next version for the same model. The project rate supersedes the fixture default. Historical changes dirty the affected minute summaries. Reads rebuild unfinished summaries from source records, and the worker also processes them in batches. Durations are retained in the summaries for exact percentile calculations. The manual rebuild queues all source minutes. A reported amount overrides an estimate.

Admins may configure staging or production publication triggers in Releases. Promoting a configured label requires an admin and atomically queues a comparison on that snapshot. Each run has its own budget. A production trigger runs after promotion and does not replace the pre-existing approval gate. Import and snapshot POST requests accept an optional UUID Idempotency-Key. Reusing the key for different published data returns 409.

For interrupted customer runners, stop the runner first. Check the provider record. Submit any recovered result with the original claim token. If no result is recoverable, use Publication triggers and reservations. A charged attempt settles at the verified amount and is excluded from scoring. Only choose never dispatched with confirmation from the provider. That action invalidates the token and permits a fresh claim. Keep credentials and personal data out of the reference field. Unresolved calls remain reserved.

### Customer-side model comparisons

Use a separate runner process with its own scoped key. Map both workflow SHAs in the experiment to pinned text model configurations. This example uses only the local fake model.

```python
from decimal import Decimal
from packages.runner.customer import work
from packages.runner.providers import Model, comparison

fixture = Model("fake", "refund-v1", 8192, 256, Decimal("2"), Decimal("0.50"), Decimal("8"))
workflow = comparison({"a" * 40: fixture, "b" * 40: fixture})
# client is an httpx.Client authenticated with the project's runner key.
# work(client, experiment_id, workflow)
```

For the OpenAI Chat Completions or Anthropic Messages adapter, configure provider `openai` or `anthropic`, a pinned revision, context and output limits, approved USD rates per million and a customer-side key from a secret manager. Only enable these for data approved for that provider. No live credentials are needed for tests. Use `model.generate(prompt, limit, on_text=callback)` to stream. Preflight uses UTF-8 length plus wrapper allowance, not the provider's tokenizer. Use provider-side spend controls too. Ambiguous failures, incomplete streams and unpriced cache writes require reconciliation. No automatic provider retries.

Privacy, limits and access supports optional concurrent, rolling one-minute and UTC daily limits across runs. Daily spend uses claim time and counts open reservations from every day. The runner returns waiting when limits block dispatch. Poll again later. JSONL imports accept tags and recorded tool fixtures. Compare paired results shows regressions first, with tag filtering and a JSON download. A keyed fingerprint lets the service detect differences without retaining raw outputs. Pass the snapshot returned by PromptResolver.render as prompt_snapshot and the workflow commit as release_sha to Monitor.span.

The optional customer-side `packages.runner.rubric.assess` sends answer and numbered evidence to a tool-free model. It validates claim and source excerpts and allows one repair within its separate budget. Exact quotes establish provenance only. Review semantic judgments with a human. The server's automatic sampler remains local and deterministic. Both external adapters are tested against HTTP fixtures.

### Environments and operations

Create staging or production under a development project. Each environment is a separately authorized project ID with distinct API keys, memberships, settings and data. Only provisioned memberships appear in the switcher. A production label on a prompt and a production environment are independent choices. Creating an environment does not deploy infrastructure.

The administration panel shows queue health, outstanding reservations, time to first retained trace for new projects and recent adoption. A failed batch can be replayed after diagnosis. See [the runbook](infra/runbook.md) for upgrade, recovery and synthetic performance drills. Stop old writers and run migrations before starting the updated API and workers.

### Typed prompts, filters and gates

Use Datasets, prompts and release checks to preview a typed prompt, inspect its changes and publish it with examples. The template accepts named scalar variables of type string, number, integer or boolean. Each JSONL row supplies external_id, variables and expected. The preview generates a closed JSON Schema. The SDK method `PromptResolver.render_values(label, values, fallback)` performs single-pass substitution and returns the rendered text and snapshot ID.

Pin baseline_model and candidate_model to the exact revision names your runner returns in model_revision. For a model-only comparison, use the same build SHA and configure the runner with (SHA, revision) keys. Missing pins, latest or preview suffixes and simultaneous changes to model and build make a run exploratory. A production promotion requires a matching non-exploratory pass on the current label revision. Older reports without pin information require a fresh comparison. Use absolute_latency_ms or absolute_cost_usd for a zero baseline. The latter is the total cost per case across repetitions.

Advanced trace filters operate across pages. Only enter non-sensitive references. SDK tags are restricted to refund, support, checkout, billing, search and test. The cost breakdown groups estimates, reported amounts, fees and missing prices. The service evaluates prices at the attempt start time. Customer-run spend is separate from monitored traffic.

The worker checks backlog age and configurable stale request timeouts. Notification cooldown applies to repeats of the same transition. Maintenance runs separately from ingestion. The offline SDK benchmark can be run with `.venv/bin/python scripts/sdk_benchmark.py`.

### Setup verification and review

Set TRACELY_KEY to a project ingest key and TRACELY_URL to the HTTPS collector or local API. Run `.venv/bin/python -m tracely.verify` to send one synthetic two-span trace. The command checks an opaque batch receipt without using read privileges. Exit codes are 0 for processed, 1 for queue failure or timeout, and 2 for setup errors.

An organization founder manages project creation and administrator assignments. The other project administration controls remain available to delegated admins. A blind reviewer selects supported, unsupported or abstain without seeing the machine verdict. A disagreement needs another independent vote. Conflicting votes are marked disputed. Completed reviews keep both the original score and human outcome.

Set TRACELY_PLATFORM_LOGS=1 to emit structured API timing and status records to the service log. These use route patterns and exclude request bodies, query strings and credentials. Route platform logs separately from customer traces.

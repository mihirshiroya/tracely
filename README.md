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

# Tracely

Local synthetic development on Linux with Docker Compose v2, uv 0.13.9, Python 3.12.14, Node 24.22.3 and pnpm 11.25.0. Containers reuse the Linux dependencies mounted from the checkout.

Run `make setup && make migrate && make seed && make dev`. Open port 5173. API docs run on port 8000 at /docs. Use `make lint test` with the stack running. After API changes run `make generate`. Stop with `docker compose down`. Keep the generated .env with the local database volume.

## Try the refund journey

Use http://localhost:5173 on the development machine. Enter as admin, filter errors, inspect the order timeout, and open the unsupported claim. Confirm or overturn it. Expand **Save as a release test**, review the synthetic template, opt in and freeze it. Run the broken and fixed candidates. The fake provider simulates a regression on orders 6 through 11.

With Chromium installed, run `.venv/bin/python tests/journey.py`. Run `.venv/bin/python -m packages.runner.check fixed` for the passing fixture and replace fixed with broken for the expected exit code 1.

## Scope

This is a local synthetic prototype. Anyone with local access can assume any demo role. Do not expose it publicly or send customer data. See docs/evidence for limitations by step and infra/runbook.md for operations. The app does not call paid models. The fake comparisons demonstrate the gate logic and do not evaluate a custom prompt's quality.

See [implementation status](docs/IMPLEMENTATION_GUIDE.md) for the step commits and verification record.

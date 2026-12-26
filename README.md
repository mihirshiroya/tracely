# Tracely

Local synthetic development on Linux with Docker Compose v2, uv 0.13.9, Python 3.12.14, Node 24.22.3 and pnpm 11.25.0. Containers reuse the Linux dependencies mounted from the checkout.

Run `make setup && make migrate && make seed && make dev`. Open port 5173. API docs run on port 8000 at /docs. Use `make lint test` with the stack running. After API changes run `make generate`. Stop with `docker compose down`. Keep the generated .env with the local database volume.

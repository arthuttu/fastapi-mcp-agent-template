# Load tests (Locust)

Locust drives the locations API so you can see latency and error rates for the
PostgreSQL-backed routes. It is for local runs only and is not part of CI.

It covers `GET`, `POST` (create and update) and `DELETE` on `/api/v1/locations`. It does not
call departures, weather, briefing or `/mcp`, because those call rate-limited upstream APIs.

Task weights in `locustfile.py` give reads 20 of 24 slots (about 83% of requests), updates 2
(about 8%), and creates and deletes 1 each (about 4% each). With one user this measures baseline latency, not contention.

## Run

1. Start PostgreSQL and apply migrations: `make db-up`, then `make db-migrate`.
2. In one terminal, start the API: `make run-server`.
3. In another terminal, run the test: `make load-test`. It runs one user for 60 seconds, headless.

For the web UI instead, run `uv run --env-file .env --project tests/load locust -f tests/load/locustfile.py`
and open http://localhost:8089.

The test sends `AUTH_TOKEN` from `.env` when it is set. It writes a location with alias
`load-home` and temporary `load-*` aliases, and removes them when the run stops. Avoid saving
your own places with the `load-` prefix.

## Dependencies

Locust is pinned in this folder's own `pyproject.toml`, so the app's `uv sync` does not install
it. After changing that file, run `uv lock --project tests/load`.

# Commute Briefing Agent

A commute briefing service for the Helsinki area. It combines live HSL departures with current weather, and will expose both through FastAPI and MCP.

## Status

- Done: async Digitransit and Open-Meteo clients, shared retry and error handling, tests. FastAPI with PostgreSQL (Alembic migrations), MCP server with bearer-token auth, LLM agent with per-run caps, JSON logs with request IDs, Docker image, and CI (ruff, ty, pytest).
- Not done: see "Deliberately not built" below.

## Run everything with Docker

```sh
cp .env.example .env        # set POSTGRES_*, DIGITRANSIT_API_KEY, MCP_AUTH_TOKEN
docker compose --env-file .env up -d --build
curl http://localhost:8000/health
```

Compose starts PostgreSQL, applies migrations in a one-shot `migrate` service, then starts the API on port 8000. The image runs as a non-root user and contains only runtime dependencies.

Next you need to add locations. Example:

```sh
curl -X POST http://localhost:8000/api/v1/locations   -H 'Content-Type: application/json'   -d '{"alias":"home","lat":60.2055,"lon":24.6559,"stop_id":"HSL:2112401"}'
```

Then you trigger the query be running:

```sh
make run-agent
```

## Setup

Requires [uv](https://docs.astral.sh/uv/), [Docker](https://docs.docker.com/get-docker/) (for PostgreSQL and the tests), and a [Digitransit](https://digitransit.fi/) API key.

```sh
make sync
cp .env.example .env   # then set DIGITRANSIT_API_KEY, POSTGRES_PASSWORD and DATABASE_URL
make db-up             # start PostgreSQL in Docker
make db-migrate        # create the schema
```

The app does not create tables on startup. Run `make db-migrate` before starting the server, and again after pulling new migrations.

## Database

- PostgreSQL 19, driver `psycopg` (v3), schema managed by Alembic (`migrations/`).
- Change a model in `src/commute/db/models.py`, then run `make db-revision m="describe the change"`. Review the generated file before committing it.
- `make db-downgrade` rolls back the latest migration.
- Tests run against a real PostgreSQL. By default `make test` starts a throwaway container with testcontainers, which needs Docker. Set `TEST_DATABASE_URL` to use an existing server instead. Its database name must contain `test`, because the tests truncate tables.
- No test calls a real LLM. An autouse fixture disables model requests, so a test that forgets to use a fake model fails instead of spending credits. The agent tests use pydantic-ai's `FunctionModel`.

## Security and limits

- `/mcp` requires `MCP_AUTH_TOKEN`. Set it in `.env` and send it as `Authorization: Bearer <token>`. When it is unset, the server logs a warning and accepts unauthenticated requests, which is for local development only.
- The agent sends the same token and stops a run after `AGENT_MAX_TOOL_CALLS` tool calls or `AGENT_MAX_REQUESTS` model requests (defaults 10 and 20).
- Each agent run logs its request count, tool calls, token usage and duration.
- **The REST API under `/api/v1` has no authentication.** Only `/mcp` checks `MCP_AUTH_TOKEN`. Anyone who can reach port 8000 can create, change or delete saved places. Compose publishes port 8000 on all interfaces, so on a shared network either bind it to `127.0.0.1` or put the API behind a reverse proxy that handles auth before going further.

## Usage

```sh
make run-departures   # next departures at HSL:2112402
make run-weather      # current weather in Espoo
```

## Development

Run `make help` for all targets. The main ones:

| Target | Purpose |
| --- | --- |
| `make test` | Run tests |
| `make coverage` | Tests with coverage report |
| `make check` | Lint, format check, type check, tests |
| `make format` | Apply ruff formatting |
| `make typecheck` | Type-check with ty |
| `make build` | Build sdist and wheel |
| `make clean` | Remove caches and build output |

## Layout

```text
src/commute/
├── main.py            # app factory, lifespan, MCP mount
├── config.py          # settings from .env
├── auth.py            # bearer-token check for /mcp
├── agent.py           # pydantic-ai agent with per-run caps and logging
├── mcp_server.py      # MCP tools (read-only)
├── services.py        # business logic, shared by REST and MCP
├── resources.py       # engine, HTTP clients, shared for the app lifetime
├── api/               # REST routes and schemas
├── db/                # models, repository, session
├── domain/models.py   # Departure, Weather, Briefing
└── clients/           # Digitransit, Open-Meteo, shared retry helper
migrations/            # Alembic revisions
tests/                 # pytest, respx mocks, JSON fixtures, real PostgreSQL
```

## Architecture

```mermaid
flowchart LR
    user([User]) -->|REST| api
    agent["LLM agent<br/>(pydantic-ai, Groq)"] -->|MCP, Streamable HTTP<br/>bearer token| mcp
    subgraph app["FastAPI process"]
        api["REST routes<br/>/api/v1"] --> services
        mcp["MCP server<br/>/mcp"] --> services
        services["services.py<br/>business logic"] --> repo["db/repository.py"]
        services --> clients["clients/<br/>Digitransit, Open-Meteo"]
    end
    repo --> pg[(PostgreSQL)]
    clients -->|GraphQL| hsl[Digitransit HSL API]
    clients -->|HTTP| meteo[Open-Meteo API]
```

REST and MCP are thin wrappers over the same `services.py` functions, so the two interfaces cannot drift apart. The MCP tools are read-only: they can list saved places and fetch departures and weather, and they cannot change data.

## Architecture decisions

Each decision lists the trade-off that was accepted.

- **FastAPI and MCP in one process.** Both need the same database engine, HTTP clients and services, so one process shares them. Cost: REST and MCP fail together, and the two cannot be scaled separately.
- **Alembic migrations, not `create_all`.** Schema changes are versioned and reviewable. `alembic check` reports models that drift from the migrations, and it is run by hand, not in CI yet. Cost: an extra step before the app starts (`make db-migrate`).
- **Separate HTTP clients for Digitransit and Open-Meteo.** Digitransit needs a subscription-key header, and Open-Meteo must not receive it. A shared client leaked the key to the wrong place in an earlier version. Cost: two clients to close.
- **Retries and timeouts in one helper.** `clients/upstream.py` retries only transient failures (network errors, 429, 5xx), with randomized exponential backoff, and stops after 20 s in total. Authentication and bad-request errors are not retried. Cost: a slow upstream can hold a request for up to 20 s before failing.
- **One static bearer token for `/mcp`.** One service calls one endpoint, so a shared secret is enough. Cost: anyone with the token has full access, and rotating it needs a restart.
- **Per-run caps on the agent.** `UsageLimits` stops a model that keeps calling tools. Cost: a legitimate long answer can hit the cap and fail.
- **Weather cache in memory.** A `TTLCache` keeps weather for 15 minutes per rounded coordinate. Cost: it does not work across processes, and the cache is lost on restart.

## Deliberately not built

These were considered and left out, to keep the project small.

- **Circuit breaker.** A breaker adds state and tuning without a clear gain at this size. Revisit when there are several upstreams or real traffic.
- **Server-side rate limiting.** The agent's per-run caps limit an agent loop. A server-side limiter would be in-memory, so it breaks with more than one process. Add it with a shared store (for example Redis) once the service runs in more than one replica.
- **LLM retries and fallback models.** The agent is a command-line client, not part of the REST request path, so a slow model does not affect users. A second model provider would also need its own key.
- **OAuth, JWT, user accounts.** The service has one caller. Add them when there are several users.
- **A separate MCP service.** The MCP tools share the services layer, the engine and the clients. A second deployment would duplicate them for no gain.
- **Prometheus, Grafana, an OpenTelemetry collector.** Structured logs carry the same information at this size
- **Kubernetes, Helm, Terraform, continuous deployment.** Docker Compose is the deployment story for a project of this size.
- **Repository interfaces.** The layers are already thin. Interfaces would exist for show.
- **asyncpg.** See the driver decision above.

## Issues

- The weather cache does not work across multiple processes, and it is not safe under race conditions. It is sufficient for a single-process prototype.
- Logs are JSON with a request ID, but uvicorn's own access log is still plain text, because uvicorn configures its own loggers.
- Prompt-injection risk is reduced, not removed. The tools are read-only and return typed data, but an LLM can still be misled by the content of its tool results.

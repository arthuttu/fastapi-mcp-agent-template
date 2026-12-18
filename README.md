# Commute Briefing Agent

A commute briefing service for the Helsinki area. It combines live HSL departures with current weather, and will expose both through FastAPI and MCP.

## Status

- Done: async Digitransit and Open-Meteo clients, shared retry and error handling, tests. FastAPI and SQLite, MCP server
- Planned: LLM agent.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and a [Digitransit](https://digitransit.fi/) API key.

```sh
make sync
cp .env.example .env   # then set DIGITRANSIT_API_KEY
```

## Usage

```sh
make run-departures   # next departures at HSL:2112402
make run-weather      # current weather in Espoo
```

## Development

Run `make help` for all targets. The main ones:

| Target | Purpose |
|---|---|
| `make test` | Run tests |
| `make coverage` | Tests with coverage report |
| `make check` | Lint, format check, type check, tests |
| `make format` | Apply ruff formatting |
| `make typecheck` | Type-check with ty |
| `make build` | Build sdist and wheel |
| `make clean` | Remove caches and build output |

## Layout

```
src/commute/
├── config.py          # settings from .env
├── errors.py          # upstream error types
├── models.py          # Departure, Weather
└── clients/
    ├── upstream.py    # shared request helper with retries
    ├── digitransit.py # HSL GraphQL departures
    └── weather.py     # Open-Meteo current weather
tests/                 # pytest, respx mocks, JSON fixtures
```

## Issues:
- Caching is overly simple. Doesn't work if there are multiple processes, races, etc.
- Logging format and lack of it.

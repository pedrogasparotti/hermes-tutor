# Self-hosted Langfuse for Hermes

Langfuse traces every Hermes turn: each model call (tokens, latency) and each tool call (inputs and results).
It runs only on this Mac, in Docker Desktop, at http://localhost:3000. Hermes sends traces through the
official `langfuse` plugin (Hermes plugin catalog; SDK `langfuse==4.15.2`).

## Files

| File | What it is |
|---|---|
| `docker-compose.yml` | Langfuse's official file, **unmodified**. Its source commit is in `SOURCE`. |
| `docker-compose.override.yml` | Our changes: ports on 127.0.0.1 only, sign-up off, AI gateway not started, memory caps |
| `clickhouse/` | ClickHouse low-memory settings (clickhouse.com/docs/operations/tips): 1.2 GiB ceiling, 512 MiB mark cache, 2 threads, system log tables off except `query_log` (the worker reads it; kept 3 days) |
| `make_env.py` | Creates `~/.config/langfuse-local/langfuse.env` (mode 600) with random secrets, the image tag, `TELEMETRY_ENABLED=false` and headless init (org and project `hermes`, API keys, admin user). Prints names only, and never overwrites. |
| `lf` | `up`, `down [-v]`, `status`, `health`, `logs`, `check`, `api PATH`, `backup` |

## Sign in

- **User:** `admin@hermes.local`. Sign-up is disabled, so this is the only account.
- **Password:** the `LANGFUSE_INIT_USER_PASSWORD` line of `~/.config/langfuse-local/langfuse.env`. Read it in your own terminal; don't paste it into a chat.

## Memory (16 GB Mac)

- **Docker Desktop:** 4 GiB, 4 CPUs, 1 GiB swap. Set in `settings-store.json`; the backup is `settings-store.json.bak-20261216T-langfuse`.
- **At idle, first start:** about 1.5 GiB in total.

| Service | Use at idle | Cap |
|---|---|---|
| web | 622 MiB | 1 GiB |
| worker | 379 MiB | 768 MiB |
| ClickHouse | 249 MiB | 1.5 GiB |
| MinIO | 143 MiB | 384 MiB |
| Postgres | 89 MiB | 512 MiB |
| Redis | 9 MiB | 256 MiB |

## Never

- Run `docker compose config` without `--quiet`, or `docker inspect` on these containers: both print the secrets.
- Change `ENCRYPTION_KEY`, `SALT` or the database passwords once data exists.

## Upgrade

1. Change `LANGFUSE_IMAGE_TAG` in `langfuse.env`, and `IMAGE_TAG` in `make_env.py` to match.
2. Run `lf backup`, then `lf up`.
3. Check `lf health` and the version at `/api/public/health`.

## Remove

1. Run `hermes plugins disable langfuse`.
2. Delete the marked Langfuse block in `~/.hermes/.env`.
3. Run `lf down -v`, which deletes all trace data.

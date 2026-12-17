# Self-hosted Langfuse for Hermes (on demand)

Langfuse traces every Hermes turn: each model call (tokens, latency) and each tool call. Content is captured
"sanitized", the plugin default. It runs only on this Mac, in Docker Desktop, at http://localhost:3000. Hermes
sends traces through the official `langfuse` plugin (Hermes plugin catalog, 2.1.1; SDK `langfuse==4.15.2`).

**It is on demand:** off by default, on while you look at something.

```
lf up        # starts Docker Desktop if needed, then Langfuse, then enables the Hermes plugin (about 40 s)
lf traces    # recent turns without content: --since 2h, --session ID, --trace ID, --json
lf down      # disables the plugin, stops Langfuse, quits Docker Desktop if nothing else runs in it
```

Turns made while it is off are not traced. The plugin is enabled and disabled live; no gateway restart is
needed. `hermes plugins enable` logs a "dependencies were installed after this process started" warning from
its own short-lived process, not from the gateway: ignore it.

## Why on demand (measured 2026-12-16)

The plan allowed always-on only if, with Langfuse up, the 21 data drills on qwen3.5:4b met all four limits:
latency at most 15% slower, pass rate not significantly lower, swap growth under 1 GiB, no critical memory
pressure. Two limits failed:

| Same 21 drills, qwen3.5:4b, harness v0.7.2 | Runs | Passed | Median | Middle half |
|---|---|---|---|---|
| Before (15-16 Dec) | 63 | 46 | 47 s | 26-67 s |
| Langfuse up (16 Dec 22:40) | 21 | 16 (Fisher p = 1.00) | 70 s | 66-93 s |

- **Swap:** grew by 2.4 GB at peak, from 6.0 to 8.4 GB.
- **Cause:** Ollama's prompt cache.
  - With Docker running, it kept nothing between requests: 0 tokens reused in 51 requests, so every turn re-read its 13k-token prompt (about 28 s).
  - With Docker stopped, a turn reused about 13.4k tokens and the four x drills took 28-39 s instead of 61-66 s.
  - The plugin itself is not the cause: it was enabled in both cases, and it only reads the requests.

## Langfuse UI vs our HTML pages

Decided by Pedro on 2026-12-16: our HTML pages stay as they are, outside Langfuse, and nothing is integrated.

- **Langfuse can't host them:** its dashboards are built from its own widgets, over its own data (traces, observations, scores). Custom HTML can't be embedded.
- **`reports/dashboard.html`** (drill statistics) uses data Langfuse never receives: `exercises/results.jsonl` and the run transcripts. A widget can't compute its Wilson intervals, Fisher tests, drill × model heatmap or pass^k either.
- **`panels/langfuse-panels.html`** (built by `panels.py` from Langfuse data): its stacked time split per turn and its fitted tokens-per-second line have no widget equivalent. Latency and tokens per call could be rebuilt as widgets.
- **Path not taken:** if native widgets are ever wanted, send each drill's outcome as a Langfuse score (`POST /api/public/scores`), matched to its trace by the session id in `exercises/runs/*.json`. Pass rate and latency would then sit side by side in the Langfuse UI.

## Files

| File | What it is |
|---|---|
| `docker-compose.yml` | Langfuse's official file, **unmodified**. Its source commit is in `SOURCE`. |
| `docker-compose.override.yml` | Our changes: ports on 127.0.0.1 only, sign-up off, AI gateway not started, memory caps |
| `clickhouse/` | ClickHouse low-memory settings (clickhouse.com/docs/operations/tips): 1.2 GiB ceiling, 512 MiB mark cache, 2 threads, system log tables off except `query_log` (the worker reads it; kept 3 days) |
| `make_env.py` | Creates `~/.config/langfuse-local/langfuse.env` (mode 600) with random secrets, the image tag, `TELEMETRY_ENABLED=false` and headless init (org and project `hermes`, API keys, admin user). Prints names only, and never overwrites. |
| `lf` | `up`, `down [-v]`, `status`, `health`, `logs`, `check`, `api PATH`, `backup`, `traces` |
| `lfq.py` | `lf traces`: reads the real-time Observations API v2, never the prompt, response or metadata fields |

## Finding a turn

- **Discord:** tag `platform:discord`.
- **Cron jobs:** tags `trigger:cron` and `cron-job:<id>`.
- **`hermes -z` one-shots and drills:** these run inside the gateway, tagged `platform:cli`. A drill's Hermes session ID is in `exercises/runs/<time>-<drill>.json`; use `lf traces --since 1d --session <id>`.

## Sign in

- **User:** `admin@hermes.local`. Sign-up is disabled, so this is the only account.
- **Password:** the `LANGFUSE_INIT_USER_PASSWORD` line of `~/.config/langfuse-local/langfuse.env`. Read it in your own terminal; don't paste it into a chat.

## Memory (16 GB Mac)

- **Docker Desktop:** 4 GiB, 4 CPUs, 1 GiB swap, AutoStart off. Set in `settings-store.json`; the backup is `settings-store.json.bak-20261216T-langfuse`.
- **At idle, first start:** about 1.5 GiB inside the VM; the VM took about 1.4 GB of the Mac's RAM.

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

1. Run `lf up`, then `lf backup`, while the current version still runs.
2. Change `LANGFUSE_IMAGE_TAG` in `langfuse.env`, and `IMAGE_TAG` in `make_env.py` to match.
3. Run `lf up` again: it pulls the new images and recreates the containers.
4. Check `lf health` and the version at `/api/public/health`.

## Remove

1. Run `lf down -v`, which also deletes all trace data.
2. Run `hermes plugins remove langfuse`.
3. Delete the marked Langfuse block in `~/.hermes/.env`.

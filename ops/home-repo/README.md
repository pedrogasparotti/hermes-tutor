# Versioning Hermes's own capabilities

`~/dev/hermes` versions the channel between Claude and Hermes. This folder versions **Hermes himself**,
which lives in `~/.hermes`:

| Repo | What it tracks |
|---|---|
| `~/.hermes` (git, branch `main`) | `SOUL.md`, `config.yaml`, `memories/`, `skills/`, `cron/jobs.json`, `scripts/`, `plugins/`, `hooks/` |
| `~/.hermes/ram-price-tracker` (its own git) | The RAM tracker Hermes built: code and data |

`~/.hermes` is versioned the way Hermes's docs version a profile
(`hermes-agent/website/docs/user-guide/profile-distributions.md`).

## What is never tracked

- secrets: `.env*`, `auth.json`, `shared/nous_auth.json`, `vault/`, `platforms/`, `pairing/`;
- runtime state and databases;
- sessions, logs, caches and plans;
- `hermes-agent/`: Hermes's code, versioned upstream on GitHub.

The allowlist is in `gitignore`, which is installed as `~/.hermes/.gitignore`.

## Pieces

| File | Role |
|---|---|
| `gitignore` | Allowlist, plus Hermes's denylist and the two paths it misses (`.env.bak-*`, `nous_auth.json`) |
| `scan_secrets.py` | Pre-commit secret gate in both repos. It names only `path:line pattern` and never prints a match. Tests: `tests/test_scan_secrets.py` |
| `allow.txt` | False positives, one per line (`<path glob><TAB><pattern>  # why`), added only after reading the finding |
| `snapshot.sh` | Commits both repos when something changed, using a local identity (`Hermes home snapshot`) |
| `local.hermes.home-snapshot.plist` | launchd job that runs `snapshot.sh` daily at 23:50. Log: `~/Library/Logs/hermes-home-snapshot.log` |
| `install.sh` | Idempotent: `.gitignore`, `git init`, hooks; `--launchd` also loads the daily job |

## Use

Snapshot before and after any change to Hermes. This replaces `.bak` copies for tracked files.

```bash
bash ~/dev/hermes/ops/home-repo/snapshot.sh "before: <change>"
```

Inspect history and restore a file:

```bash
git -C ~/.hermes log --stat -5          # what changed, when
git -C ~/.hermes diff HEAD~1 -- skills/ # what a change did to the skills
git -C ~/.hermes checkout <sha> -- skills/<name>/SKILL.md   # restore one file
```

## Remove

```bash
launchctl bootout gui/$(id -u)/local.hermes.home-snapshot
rm ~/Library/LaunchAgents/local.hermes.home-snapshot.plist
rm -rf ~/.hermes/.git ~/.hermes/.gitignore
rm ~/.hermes/ram-price-tracker/.git/hooks/pre-commit
```

No Hermes file changes when you remove it.

## Remote

None: this is local only. Before adding a remote, read `memories/USER.md`, which holds personal details.

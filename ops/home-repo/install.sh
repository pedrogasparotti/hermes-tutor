#!/bin/bash
# Install the pieces that version Hermes's own capabilities. Idempotent; commits nothing.
#   install.sh            .gitignore + git repo in ~/.hermes, secret-gate hooks in both repos
#   install.sh --launchd  also install and load the daily snapshot job (local.hermes.home-snapshot)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
home_repo="$HOME/.hermes"
tracker="$HOME/.hermes/ram-price-tracker"
py=/opt/homebrew/bin/python3
marker="# secret gate installed by ~/dev/hermes/ops/home-repo/install.sh"

cp "$here/gitignore" "$home_repo/.gitignore"
if [ ! -d "$home_repo/.git" ]; then
  git -C "$home_repo" init -q -b main
  echo "install: created git repo in $home_repo"
fi

for repo in "$home_repo" "$tracker"; do
  hooks="$repo/$(git -C "$repo" rev-parse --git-path hooks)"
  hook="$hooks/pre-commit"
  if [ -e "$hook" ] && ! grep -qF "$marker" "$hook"; then
    echo "install: $hook exists and is not ours; leaving it alone" >&2; exit 1
  fi
  mkdir -p "$hooks"
  printf '#!/bin/sh\n%s\nexec %s -I %s/scan_secrets.py --staged\n' "$marker" "$py" "$here" > "$hook"
  chmod +x "$hook"
  echo "install: secret gate -> $hook"
done

if [ "${1:-}" = "--launchd" ]; then
  plist="$HOME/Library/LaunchAgents/local.hermes.home-snapshot.plist"
  cp "$here/local.hermes.home-snapshot.plist" "$plist"
  domain="gui/$(id -u)"
  launchctl bootout "$domain/local.hermes.home-snapshot" 2>/dev/null || true
  launchctl bootstrap "$domain" "$plist"
  echo "install: loaded local.hermes.home-snapshot (daily 23:50)"
fi

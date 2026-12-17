#!/bin/bash
# Commit Hermes's own capabilities when they changed: ~/.hermes (allowlist in its .gitignore) and the
# RAM tracker Hermes built (~/.hermes/ram-price-tracker, its own repo). Each commit passes the
# pre-commit secret gate (scan_secrets.py). Run daily at 23:50 by launchd (local.hermes.home-snapshot)
# and by Claude before and after any change to Hermes:  snapshot.sh "before: install langfuse plugin"
# Commits use a local identity, never a personal one. SNAPSHOT_TRAILER (optional) is appended as the
# last paragraph, e.g. a Co-Authored-By line when Claude runs it.
set -u
note="${1:-daily snapshot}"
trailer="${SNAPSHOT_TRAILER:-}"
ident=(-c user.name="Hermes home snapshot" -c user.email="hermes-home@localhost")
status=0

commit_repo() {
  local repo="$1" n changed
  if ! git -C "$repo" rev-parse --git-dir >/dev/null 2>&1; then
    echo "snapshot: $repo is not a git repo"; return 1
  fi
  git -C "$repo" add -A || return 1
  if git -C "$repo" diff --cached --quiet; then
    echo "snapshot: $repo unchanged"; return 0
  fi
  n=$(git -C "$repo" diff --cached --name-only | wc -l | tr -d ' ')
  changed=$(git -C "$repo" diff --cached --name-status | head -40)
  if git -C "$repo" "${ident[@]}" commit -q -m "$note: $n file(s), $(date '+%Y-%m-%d %H:%M')" -m "$changed" \
       ${trailer:+-m "$trailer"}; then
    echo "snapshot: $repo committed $n file(s) as $(git -C "$repo" rev-parse --short HEAD)"
  else
    echo "snapshot: $repo commit FAILED (see the secret-scan lines above); the changes stay staged"; return 1
  fi
}

echo "snapshot: $(date '+%Y-%m-%d %H:%M:%S') $note"
commit_repo "$HOME/.hermes" || status=1
commit_repo "$HOME/.hermes/ram-price-tracker" || status=1
exit $status

#!/usr/bin/env bash
# Deploys new commits of one git branch to an LCA Wrench server set up as in SERVER.md («Deploying by git push»).
# The server fetches; nobody needs a login on it. Run from cron every few minutes, e.g.
#   */3 * * * * LCAW_SRC=$HOME/lca-wrench LCAW_DIR=$HOME/lcaw-server LCAW_BRANCH=deploy/test $HOME/lca-wrench/scripts/server-autodeploy.sh
#   LCAW_SRC     git checkout the image is built from (reset to the branch: keep no own changes there)
#   LCAW_DIR     folder with docker-compose.yml, server.env, data/
#   LCAW_BRANCH  the branch to follow; LCAW_REPO the repository (default: github.com/lca-wrench/lca-wrench)
# A new commit: a backup (one more of the rotating ones, as at night), build the image, restart, wait for the
# health check. If the image does not build or the new version does not come up, the previous one keeps or starts
# running again. A changed mcp/ also rebuilds the Claude Desktop extension offered for download.
# Result: $LCAW_DIR/data/deploy-status.json (admin page, «Version») and $LCAW_DIR/deploy.log.
# A commit that failed is not tried again: push a new one.
set -uo pipefail

# all in one function: bash reads it whole before running, so the git reset below may replace this file
main() {
: "${LCAW_SRC:?}" "${LCAW_DIR:?}" "${LCAW_BRANCH:?}"
REPO=${LCAW_REPO:-https://github.com/lca-wrench/lca-wrench.git}
SERVICE=${LCAW_SERVICE:-lca-wrench}
STATUS=$LCAW_DIR/data/deploy-status.json

exec 9>"$LCAW_DIR/.deploy.lock"
flock -n 9 || exit 0  # the last run is still going

cd "$LCAW_SRC" || exit 1
git fetch -q "$REPO" "$LCAW_BRANCH" 2>/dev/null || exit 0  # no such branch (yet), or no network: nothing to do
NEW=$(git rev-parse FETCH_HEAD)
[ "$NEW" = "$(cat "$LCAW_DIR/.deployed" 2>/dev/null)" ] && exit 0
[ "$NEW" = "$(cat "$LCAW_DIR/.failed" 2>/dev/null)" ] && exit 0

SUBJECT=$(git log -1 --format=%s "$NEW")
AUTHOR=$(git log -1 --format=%an "$NEW")
OLD=$(git rev-parse HEAD)
RUNLOG=$(mktemp)
trap 'cat "$RUNLOG" >> "$LCAW_DIR/deploy.log"; rm -f "$RUNLOG"' EXIT
exec >>"$RUNLOG" 2>&1
echo "== $(date -Iseconds) $LCAW_BRANCH ${NEW:0:10} $SUBJECT ($AUTHOR)"

compose() { (cd "$LCAW_DIR" && docker compose "$@"); }
status() {  # STATE MESSAGE
  STATE=$1 MSG=$2 COMMIT=$NEW SUBJECT=$SUBJECT AUTHOR=$AUTHOR BRANCH=$LCAW_BRANCH RUNLOG=$RUNLOG python3 - "$STATUS" <<'PY'
import json, os, sys, time
e, path = os.environ, sys.argv[1]
log = open(e["RUNLOG"], errors="replace").read()[-4000:] if e["STATE"] == "failed" else ""
with open(path + ".tmp", "w") as f:
    json.dump({"state": e["STATE"], "message": e["MSG"], "commit": e["COMMIT"], "subject": e["SUBJECT"],
               "author": e["AUTHOR"], "branch": e["BRANCH"], "time": time.time(), "log": log}, f)
os.replace(path + ".tmp", path)
PY
}
fail() { echo "FAILED: $1"; git reset -q --hard "$OLD"; echo "$NEW" > "$LCAW_DIR/.failed"; status failed "$1"; exit 1; }

IMAGE=$(compose config --images "$SERVICE" | head -1)
name=${IMAGE##*/}
if [[ $name == *:* ]]; then PREVIOUS=${IMAGE%:*}:previous; else PREVIOUS=$IMAGE:previous; fi
container() { compose ps -q "$SERVICE"; }

status deploying ""
if [ -n "$(compose ps -q --status running "$SERVICE")" ]; then
  compose exec -T "$SERVICE" python -m lca_wrench.server backup \
    || fail "The backup before the update failed; nothing was changed."
fi
git reset -q --hard "$NEW" || fail "git reset failed."
docker image inspect "$IMAGE" >/dev/null 2>&1 && docker tag "$IMAGE" "$PREVIOUS"
docker build -q -t "$IMAGE" . || fail "The image did not build; the previous version keeps running."
compose up -d "$SERVICE"

healthy() {  # waits until the container passes its health check (every 30 s): up to 3 minutes
  local h
  for _ in $(seq 60); do
    h=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$(container)" 2>/dev/null)
    if [ "$h" = healthy ] || [ "$h" = running ]; then return 0; fi
    sleep 3
  done
  return 1
}
if ! healthy; then
  compose logs --tail 60 "$SERVICE"
  docker image inspect "$PREVIOUS" >/dev/null 2>&1 \
    || fail "The new version did not start (health check), and there is no previous image to go back to."
  docker tag "$PREVIOUS" "$IMAGE" && compose up -d "$SERVICE"
  healthy || fail "The new version did not start (health check), and the previous one does not come up either."
  fail "The new version did not start (health check); the previous version runs again."
fi

note="Deployed."
if [ -d mcp ] && command -v npm >/dev/null && { [ ! -f "$LCAW_DIR/data/downloads/lca-wrench.mcpb" ] || ! git diff --quiet "$OLD" "$NEW" -- mcp; }; then
  if (cd mcp && npm ci --no-audit --no-fund --silent && npm run pack --silent) && mkdir -p "$LCAW_DIR/data/downloads" \
      && cp mcp/lca-wrench.mcpb "$LCAW_DIR/data/downloads/lca-wrench.mcpb"; then
    note="Deployed, with a new Claude Desktop extension."
  else
    note="Deployed; the Claude Desktop extension did not build, the previous one is still offered."
  fi
fi
echo "$NEW" > "$LCAW_DIR/.deployed"
rm -f "$LCAW_DIR/.failed"
status ok "$note"
echo "$note"
}
main "$@"

#!/usr/bin/env bash
# Health-gated deployment of the app on the local Docker host (ADR-0006).
#
#   1. back up the data directory
#   2. build the new image, tagged with the version (git SHA by default)
#   3. start it and wait for the container healthcheck (/ready)
#   4. success  -> delete older images of this app, keep only the running one
#      failure  -> roll back to the previous image, delete the failed one, exit 1
#
# Used by the GitHub Actions deploy workflow (self-hosted runner) and by `make deploy`.
# Database migrations will be added here before step 3 once the database exists.
set -euo pipefail

cd "$(dirname "$0")/.."

# On Linux and macOS the container runs as the host user so the bind-mounted data directory is
# writable. On Windows it keeps the image's user: Git Bash reports an id that no other way of starting
# the app uses, and files written by one user would be read-only for the other.
case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*) ;;
  *)
    export MYPORTFOLIO_UID="${MYPORTFOLIO_UID:-$(id -u)}"
    export MYPORTFOLIO_GID="${MYPORTFOLIO_GID:-$(id -g)}"
    ;;
esac

COMPOSE=(docker compose -f deploy/docker-compose.yml)
IMAGE_REPO="${IMAGE_REPO:-myportfolio}"
CONTAINER="${CONTAINER:-myportfolio}"
# the production folder (PORTFOLIO_HOME) holds data/ and .env; without it the checkout itself does
DATA_DIR="${DATA_DIR:-${PORTFOLIO_HOME:-.}/data}"
BACKUP_DIR="${BACKUP_DIR:-${PORTFOLIO_HOME:-.}/backups}"
BACKUPS_TO_KEEP="${BACKUPS_TO_KEEP:-5}"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-120}"

VERSION="${APP_VERSION:-$(git rev-parse --short=12 HEAD)}"
NEW_IMAGE="${IMAGE_REPO}:${VERSION}"
PREV_IMAGE="$(docker inspect --format '{{.Config.Image}}' "$CONTAINER" 2>/dev/null || true)"

log() { printf '[deploy] %s\n' "$*"; }

backup_data() {
  [ -d "$DATA_DIR" ] || { log "no data directory yet, skipping backup"; return 0; }
  mkdir -p "$BACKUP_DIR"
  local archive="$BACKUP_DIR/data-$(date +%Y%m%d-%H%M%S).tar.gz"
  # Written to stdout: GNU tar reads "C:/..." as an archive name on a remote host. The app's own
  # backups inside data/ are left out, so archives do not nest.
  tar -czf - --exclude=backups -C "$(dirname "$DATA_DIR")" "$(basename "$DATA_DIR")" > "$archive"
  log "backup written to $archive"
  # keep only the newest N backups
  ls -1t "$BACKUP_DIR"/data-*.tar.gz | tail -n +"$((BACKUPS_TO_KEEP + 1))" | while read -r old; do
    rm -f "$old"
  done
}

remove_images_except() {
  local keep="$1"
  docker image ls "$IMAGE_REPO" --format '{{.Repository}}:{{.Tag}}' | while read -r image; do
    if [ "$image" != "$keep" ]; then
      log "removing image $image"
      docker rmi "$image" >/dev/null 2>&1 || log "could not remove $image (still in use?)"
    fi
  done
  # untagged build leftovers of this app only (never touch other projects' images)
  docker image prune -f --filter "label=org.opencontainers.image.title=${IMAGE_REPO}" >/dev/null
}

log "deploying $NEW_IMAGE (previous: ${PREV_IMAGE:-none})"
backup_data

APP_IMAGE="$NEW_IMAGE" APP_VERSION="$VERSION" "${COMPOSE[@]}" build app

if APP_IMAGE="$NEW_IMAGE" APP_VERSION="$VERSION" \
   "${COMPOSE[@]}" up -d --no-build --wait --wait-timeout "$HEALTH_TIMEOUT" app; then
  log "$NEW_IMAGE is healthy"
  remove_images_except "$NEW_IMAGE"
  log "deploy finished"
else
  log "new version failed its healthcheck"
  if [ -n "$PREV_IMAGE" ] && [ "$PREV_IMAGE" != "$NEW_IMAGE" ]; then
    log "rolling back to $PREV_IMAGE"
    APP_IMAGE="$PREV_IMAGE" "${COMPOSE[@]}" up -d --no-build --wait --wait-timeout "$HEALTH_TIMEOUT" app \
      || log "rollback also failed, manual intervention needed"
    docker rmi "$NEW_IMAGE" >/dev/null 2>&1 || true
  else
    log "no previous image to roll back to"
  fi
  exit 1
fi

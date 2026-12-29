#!/usr/bin/env bash
# Update a native Tilora installation to the latest code on its release
# channel (TILORA_CHANNEL in backend/.env: "stable" = newest vX.Y.Z tag,
# "edge" = main), rebuild both services, and restart them.  Safe to re-run; preserves
# backend/.env, backend/config/dashboard.yaml, and storage.db.
#
# Run as the non-root account that owns the installation:
#   bash ~/tilora/deploy/update.sh
#
# Or as a one-liner:
#   curl -fsSL https://raw.githubusercontent.com/AndyG-0/tilora/main/deploy/update.sh | bash
set -euo pipefail
IFS=$'\n\t'

# Explicit branch override (for testing); when set it wins over the channel.
readonly REPOSITORY_REF_OVERRIDE="${TILORA_REPOSITORY_REF:-}"
CHANNEL="${TILORA_CHANNEL:-}"

INSTALL_HOME=""
INSTALL_DIR=""
BACKEND_DIR=""
FRONTEND_DIR=""

fail() {
  printf 'Tilora update failed: %s\n' "$*" >&2
  exit 1
}

info() {
  printf '\n==> %s\n' "$*"
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || fail "Missing required command: $1"
}

detect_install_user() {
  if [[ "${EUID}" -eq 0 ]]; then
    fail "Run this as the non-root account that owns the Tilora installation."
  fi
  INSTALL_HOME="$(getent passwd "$(id -un)" | cut -d: -f6)"
  [[ -n "$INSTALL_HOME" && -d "$INSTALL_HOME" ]] || fail "Could not determine home directory."
  INSTALL_DIR="${TILORA_INSTALL_DIR:-$INSTALL_HOME/tilora}"
  BACKEND_DIR="$INSTALL_DIR/backend"
  FRONTEND_DIR="$INSTALL_DIR/frontend"
}

check_install_dir() {
  [[ -d "$INSTALL_DIR/.git" ]] || fail "$INSTALL_DIR is not a Tilora Git checkout.  Set TILORA_INSTALL_DIR or run install.sh first."
  [[ -f "$BACKEND_DIR/.env" ]] || fail "No backend/.env found in $INSTALL_DIR.  Run install.sh first."
}

# TILORA_CHANNEL from the environment for a one-off, else backend/.env (written
# by install.sh), else stable.  To switch permanently, rerun install.sh with
# --channel or edit backend/.env.
resolve_channel() {
  if [[ -z "$CHANNEL" ]]; then
    CHANNEL="$(grep -E '^TILORA_CHANNEL=' "$BACKEND_DIR/.env" 2>/dev/null | tail -n 1 | cut -d= -f2- || true)"
  fi
  CHANNEL="${CHANNEL:-stable}"
  case "$CHANNEL" in
    stable|edge) ;;
    *) fail "Invalid TILORA_CHANNEL '$CHANNEL'.  Use 'stable' or 'edge'." ;;
  esac
}

follow_branch() {
  local branch="$1"
  git -C "$INSTALL_DIR" fetch --quiet origin "$branch"
  git -C "$INSTALL_DIR" checkout --quiet "$branch"
  # Abort if local changes would prevent a fast-forward.
  git -C "$INSTALL_DIR" merge --ff-only "origin/$branch"
}

# See follow_latest_release in install.sh / _sync_checkout in
# backend/app/update_check.py — keep them in step.  Stays put when HEAD is
# already ahead of the newest tag rather than moving back past migrations.
follow_latest_release() {
  local tag
  git -C "$INSTALL_DIR" fetch --quiet --tags --force origin
  # Plain vX.Y.Z only: vX.Y.Z-rc.N are the test channel's release candidates.
  tag="$(git -C "$INSTALL_DIR" tag --list 'v*.*.*' --sort=-v:refname | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | head -n 1 || true)"
  [[ -n "$tag" ]] || fail "No vX.Y.Z release tags found.  Set TILORA_CHANNEL=edge to follow main."
  if git -C "$INSTALL_DIR" merge-base --is-ancestor HEAD "$tag"; then
    info "Using stable release $tag"
    git -C "$INSTALL_DIR" checkout --quiet --detach "$tag"
  else
    info "Current checkout is newer than $tag; staying on it until the next stable release"
  fi
}

sync_repository() {
  info "Fetching latest code (channel: $CHANNEL)"
  if [[ -n "$REPOSITORY_REF_OVERRIDE" ]]; then
    follow_branch "$REPOSITORY_REF_OVERRIDE"
  elif [[ "$CHANNEL" == edge ]]; then
    follow_branch main
  else
    follow_latest_release
  fi
}

build_application() {
  local uv_bin
  uv_bin="$(getent passwd "$(id -un)" | cut -d: -f6)/.local/bin/uv"
  PATH="$(dirname "$uv_bin"):$PATH"
  export PATH
  require_command uv

  info "Installing backend dependencies"
  (cd "$BACKEND_DIR" && uv sync)

  info "Building frontend"
  (cd "$FRONTEND_DIR" && npm ci && npm run build)
}

install_cli() {
  info "Installing the tilora management CLI"
  uv tool install --editable "$INSTALL_DIR/cli" --force
}

restart_services() {
  info "Restarting services"
  sudo systemctl restart tilora-backend.service tilora-frontend.service
}

wait_for_health() {
  info "Waiting for the backend health check"
  for _ in $(seq 1 30); do
    if curl -fsS http://127.0.0.1:8000/api/health >/dev/null; then
      return
    fi
    sleep 2
  done
  sudo systemctl --no-pager --full status tilora-backend.service || true
  fail "The backend did not become healthy.  Review the service logs above."
}

print_completion() {
  local version
  # Releases are git tags (scripts/release.sh); rc tags and channel tags don't count.
  version="$(git -C "$INSTALL_DIR" describe --tags --match 'v[0-9]*.[0-9]*.[0-9]*' --exclude '*-*' 2>/dev/null || echo 'unknown')"
  printf '\nTilora updated to %s and is running at http://localhost:5173\n' "$version"
  printf 'View logs: journalctl -u tilora-backend -u tilora-frontend -f\n'
}

main() {
  require_command sudo
  require_command git
  require_command curl
  sudo -v
  detect_install_user
  check_install_dir
  resolve_channel
  sync_repository
  build_application
  install_cli
  restart_services
  wait_for_health
  print_completion
}

if [[ "${BASH_SOURCE[0]:-}" == "${0:-}" || "${#BASH_SOURCE[@]}" -eq 0 ]]; then
  main "$@"
fi

#!/usr/bin/env bash
set -euo pipefail

# Prerequisites check for slo-burn-rate-alerts
# Validates all tools required for demo, test, and lint lifecycles.

MISSING=0

check_tool() {
  local cmd="$1"
  local install_cmd="$2"
  local version_flag="${3:---version}"

  if command -v "${cmd}" >/dev/null 2>&1; then
    local version_output
    version_output=$("${cmd}" "${version_flag}" 2>&1 | head -n 1 || true)
    printf "  [OK] %-14s (%s)\n" "${cmd}" "${version_output}"
  else
    printf "  [MISSING] %-14s -> install with: %s\n" "${cmd}" "${install_cmd}"
    MISSING=$((MISSING + 1))
  fi
}

echo "Checking required tools..."

check_tool "docker" "brew install --cask docker" "--version"
check_tool "promtool" "brew install prometheus" "--version"
check_tool "go" "brew install go" "version"
check_tool "python3" "brew install python" "--version"
check_tool "jq" "brew install jq" "--version"
check_tool "curl" "brew install curl" "--version"
check_tool "shellcheck" "brew install shellcheck" "--version"
check_tool "yamllint" "brew install yamllint" "--version"
check_tool "actionlint" "brew install actionlint" "-version"
check_tool "hadolint" "brew install hadolint" "--version"
check_tool "golangci-lint" "brew install golangci-lint" "version"

echo ""
echo "Checking Docker Compose and daemon..."

if docker compose version >/dev/null 2>&1; then
  compose_version=$(docker compose version 2>&1 | head -n 1)
  printf "  [OK] %-14s (%s)\n" "docker compose" "${compose_version}"
else
  printf "  [MISSING] %-14s -> install Docker Compose plugin\n" "docker compose"
  MISSING=$((MISSING + 1))
fi

if docker info >/dev/null 2>&1; then
  server_version=$(docker info --format '{{.ServerVersion}}' 2>/dev/null || echo "running")
  printf "  [OK] %-14s (engine %s)\n" "docker daemon" "${server_version}"
else
  printf "  [MISSING] %-14s -> ensure Docker Desktop / daemon is started\n" "docker daemon"
  MISSING=$((MISSING + 1))
fi

echo ""
if [ "${MISSING}" -gt 0 ]; then
  echo "Prerequisites check failed: ${MISSING} tool(s) missing."
  exit 1
fi

echo "All prerequisites satisfied."

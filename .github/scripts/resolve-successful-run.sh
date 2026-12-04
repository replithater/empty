#!/usr/bin/env bash
set -euo pipefail

workflow_file="${1:?usage: resolve-successful-run.sh <workflow-file.yml> [run-id]}"
requested_run_id="${2:-}"
workflow_path=".github/workflows/$workflow_file"

if [[ -z "${GITHUB_REPOSITORY:-}" ]]; then
  echo "::error::GITHUB_REPOSITORY is not set." >&2
  exit 2
fi

if [[ -n "$requested_run_id" ]]; then
  if [[ ! "$requested_run_id" =~ ^[0-9]+$ ]]; then
    echo "::error::source_run_id must contain only digits." >&2
    exit 2
  fi
  run_json="$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$requested_run_id")"
  actual_path="$(jq -r '.path // ""' <<<"$run_json")"
  branch="$(jq -r '.head_branch // ""' <<<"$run_json")"
  conclusion="$(jq -r '.conclusion // ""' <<<"$run_json")"
  branch_ok=false
  case "$branch" in
    main|v37-handoff-intake) branch_ok=true ;;
  esac
  if [[ "$actual_path" != "$workflow_path" || "$branch_ok" != "true" || "$conclusion" != "success" ]]; then
    echo "::error::Run $requested_run_id must be a successful main-branch or v37-handoff-intake run of $workflow_path (got path=$actual_path branch=$branch conclusion=$conclusion)." >&2
    exit 1
  fi
  printf '%s\n' "$requested_run_id"
  exit 0
fi

runs_json="$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/$workflow_file/runs?branch=main&status=completed&per_page=100")"
run_id="$(jq -r '[.workflow_runs[] | select(.head_branch == "main" and .conclusion == "success")][0].id // empty' <<<"$runs_json")"
if [[ -z "$run_id" ]]; then
  echo "::error::No successful main-branch run found for $workflow_path." >&2
  exit 1
fi
printf '%s\n' "$run_id"

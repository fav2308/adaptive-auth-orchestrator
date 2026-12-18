#!/usr/bin/env bash
# Smoke test of the self-hosted stack (ADR-0050): start deploy/compose.yml with the images named
# by AAO_REGISTRY and AAO_VERSION, check the API, create one operator key per role, restart the
# dashboards with them and check that each one renders its home page. Leaves nothing behind.
#   AAO_REGISTRY=local AAO_VERSION=ci deploy/smoke.sh   # images built as local/...:ci
set -euo pipefail
: "${AAO_VERSION:?set AAO_VERSION}"
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-$(openssl rand -hex 24)}"
export AAO_PII_ENCRYPTION_KEYS="${AAO_PII_ENCRYPTION_KEYS:-k1:$(openssl rand -base64 32)}"
export AAO_PII_INDEX_KEY="${AAO_PII_INDEX_KEY:-$(openssl rand -base64 32)}"
export AAO_FINOPS_OPERATOR_KEY="" AAO_ANALYST_OPERATOR_KEY=""
compose=(docker compose -f "$(dirname "$0")/compose.yml" -p aao-smoke)
trap '"${compose[@]}" logs --tail 50 >&2 || true; "${compose[@]}" down -v --remove-orphans' EXIT

# The page at $1 contains the text $2 and no error panel (read whole: no SIGPIPE under
# pipefail).
expect_page() {
  local body
  body=$(curl -fsS "$1")
  grep -qF -- "$2" <<<"$body" || { echo "$1 does not contain: $2" >&2; return 1; }
  if [[ "$2" != "AAO_OPERATOR_KEY" ]] && grep -qF "Não foi possível carregar o painel" <<<"$body"; then
    echo "$1 shows the error panel" >&2
    return 1
  fi
}

# The API reloads operator keys every AAO_CATALOG_REFRESH_SECONDS (30 s by default): wait
# until it accepts key $1.
wait_for_key() {
  for _ in $(seq 1 45); do
    if curl -fsS -o /dev/null -H "Authorization: Bearer $1" http://127.0.0.1:8000/ops/me; then
      return 0
    fi
    sleep 2
  done
  echo "the API never accepted a new operator key" >&2
  return 1
}

"${compose[@]}" up -d --wait --wait-timeout 240
expect_page http://127.0.0.1:8000/health '"environment":"production"'
# Without its key, a dashboard says so instead of failing.
expect_page http://127.0.0.1:3100/ "AAO_OPERATOR_KEY"

key() {
  "${compose[@]}" exec -T api python -m orchestrator.cli operators create \
    --operator "smoke-$1" --role "$1" --approved-by smoke | grep '^aaop_'
}
AAO_FINOPS_OPERATOR_KEY=$(key finops)
AAO_ANALYST_OPERATOR_KEY=$(key analyst)
export AAO_FINOPS_OPERATOR_KEY AAO_ANALYST_OPERATOR_KEY
wait_for_key "$AAO_FINOPS_OPERATOR_KEY"
wait_for_key "$AAO_ANALYST_OPERATOR_KEY"
"${compose[@]}" up -d --wait --wait-timeout 120 web-finops web-analyst

expect_page http://127.0.0.1:3100/ "Visão geral"
expect_page http://127.0.0.1:3101/reviews "Nenhum caso aguardando veredito."
expect_page http://127.0.0.1:3101/policies "policy-v"
# The demo keys are not loaded outside AAO_ENVIRONMENT=local.
operators=$("${compose[@]}" exec -T api python -m orchestrator.cli operators list)
if grep -q demo <<<"$operators"; then echo "demo operator keys loaded" >&2; exit 1; fi
echo "smoke test passed"

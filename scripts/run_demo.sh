#!/usr/bin/env bash
set -euo pipefail

# SLO Multi-Window Multi-Burn-Rate Automated End-to-End Demo Runner

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

DEMO_API="http://localhost:18080"
SINK_URL="http://localhost:18081"
PROM_URL="http://localhost:19090"
AM_URL="http://localhost:19093"
GRAFANA_URL="http://localhost:13000"

PROJECT_NAME="slo-burn-rate"
ALERT_NAME="DemoAPIAvailabilityHighErrorBudgetBurnRateFastburn"

log() {
  echo -e "\033[1;34m[DEMO]\033[0m $*"
}

success() {
  echo -e "\033[1;32m[SUCCESS]\033[0m $*"
}

fail() {
  echo -e "\033[1;31m[FAILED]\033[0m $*" >&2
  exit 1
}

cd "${ROOT_DIR}"

log "Starting local SLO observability stack (docker compose)..."
docker compose -p "${PROJECT_NAME}" up -d --build

log "Waiting for services to become healthy..."
# Wait for demo-api
for i in {1..30}; do
  if curl -s -f "${DEMO_API}/healthz" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

# Wait for prometheus
for i in {1..30}; do
  if curl -s -f "${PROM_URL}/-/ready" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

# Wait for webhook sink
for i in {1..30}; do
  if curl -s -f "${SINK_URL}/healthz" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

log "Services are up and healthy:"
echo "  - Demo API:     ${DEMO_API} (traffic: ~30 RPS)"
echo "  - Webhook Sink: ${SINK_URL}/alerts"
echo "  - Prometheus:   ${PROM_URL}"
echo "  - Alertmanager: ${AM_URL}"
echo "  - Grafana:      ${GRAFANA_URL}"

# Reset any residual faults
curl -s -X POST "${DEMO_API}/admin/reset" >/dev/null

log "Stage 1: Observing healthy traffic baseline (10s)..."
sleep 10

HEALTHY_ALERTS=$(curl -s "${PROM_URL}/api/v1/alerts" | jq -r '.data.alerts[] | select(.state=="firing") | .labels.alertname' || true)
if [ -n "${HEALTHY_ALERTS}" ]; then
  fail "Unexpected alerts firing during baseline traffic: ${HEALTHY_ALERTS}"
fi
success "Baseline traffic is healthy (0 alerts firing)."

log "Stage 2: Injecting high error rate fault (40% errors)..."
log "Target SLO: 99.0% availability (error budget: 1.0%)."
log "40% error rate corresponds to a 40.0x burn rate (exceeds 14.4x fast burn threshold)."
curl -s -X POST "${DEMO_API}/admin/faults" \
  -H "Content-Type: application/json" \
  -d '{"error_rate": 0.40, "latency_ms": 0}' | jq .

log "Stage 3: Polling Prometheus API for '${ALERT_NAME}' entering 'firing' state..."
FIRING_OBSERVED=false
for i in $(seq 1 60); do
  ALERT_DATA=$(curl -s "${PROM_URL}/api/v1/alerts")
  IS_FIRING=$(echo "${ALERT_DATA}" | jq -r --arg A "${ALERT_NAME}" '.data.alerts[] | select(.labels.alertname==$A and .state=="firing") | .state' || true)

  # Check PromQL burn rates
  BURN_30S=$(curl -s "${PROM_URL}/api/v1/query?query=job:slo_burn_rate:rate30s%7Bjob=%22demo-api%22%7D" | jq -r '.data.result[0].value[1] // "0"' || true)
  BURN_2M=$(curl -s "${PROM_URL}/api/v1/query?query=job:slo_burn_rate:rate2m%7Bjob=%22demo-api%22%7D" | jq -r '.data.result[0].value[1] // "0"' || true)

  echo -ne "\r\033[K[T+${i}s] Short Window (30s) Burn Rate: ${BURN_30S}x | Long Window (2m) Burn Rate: ${BURN_2M}x | Status: ${IS_FIRING:-pending/evaluating}"

  if [ "${IS_FIRING}" = "firing" ]; then
    echo ""
    success "Alert '${ALERT_NAME}' reached FIRING state!"
    FIRING_OBSERVED=true
    break
  fi
  sleep 2
done

if [ "${FIRING_OBSERVED}" != "true" ]; then
  fail "Timed out waiting for alert '${ALERT_NAME}' to fire."
fi

# Print Alert details from Prometheus
echo ""
log "Prometheus Alert Evidence:"
curl -s "${PROM_URL}/api/v1/alerts" | jq --arg A "${ALERT_NAME}" '.data.alerts[] | select(.labels.alertname==$A)'

# Check Alertmanager and Webhook Sink notification
log "Verifying Alertmanager notification delivery to Webhook Sink..."
sleep 5
SINK_ALERTS=$(curl -s "${SINK_URL}/alerts")
echo "${SINK_ALERTS}" | jq .
RECEIVED_COUNT=$(echo "${SINK_ALERTS}" | jq 'length')
if [ "${RECEIVED_COUNT}" -eq 0 ]; then
  fail "Webhook sink did not receive any alert notification from Alertmanager."
fi
success "Webhook sink received ${RECEIVED_COUNT} alert notifications from Alertmanager."

log "Stage 4: Recovering system - resetting injected faults to healthy state..."
curl -s -X POST "${DEMO_API}/admin/reset" | jq .

log "Stage 5: Polling Prometheus API for alert resolution..."
RESOLVED_OBSERVED=false
for i in $(seq 1 45); do
  ALERT_DATA=$(curl -s "${PROM_URL}/api/v1/alerts")
  STILL_FIRING=$(echo "${ALERT_DATA}" | jq -r --arg A "${ALERT_NAME}" '.data.alerts[] | select(.labels.alertname==$A and .state=="firing") | .state' || true)

  BURN_30S=$(curl -s "${PROM_URL}/api/v1/query?query=job:slo_burn_rate:rate30s%7Bjob=%22demo-api%22%7D" | jq -r '.data.result[0].value[1] // "0"' || true)

  echo -ne "\r\033[K[Recovery T+${i}s] Short Window (30s) Burn Rate: ${BURN_30S}x | Still Firing: ${STILL_FIRING:-false}"

  if [ -z "${STILL_FIRING}" ]; then
    echo ""
    success "Alert '${ALERT_NAME}' successfully RESOLVED!"
    RESOLVED_OBSERVED=true
    break
  fi
  sleep 2
done

if [ "${RESOLVED_OBSERVED}" != "true" ]; then
  fail "Timed out waiting for alert '${ALERT_NAME}' to resolve."
fi

# Print final sink status
log "Final Webhook Sink Notification Record:"
curl -s "${SINK_URL}/alerts" | jq '.[-1]'

success "End-to-End SLO Multi-Window Multi-Burn-Rate Demo Succeeded!"

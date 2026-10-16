# Multi-Window Multi-Burn-Rate SLO Alerting Engine

> **Reference implementation, not client code.**
> Built as an open reference implementation following the Google SRE Workbook Chapter 5 ("Alerting on SLOs"). Zero proprietary or client code.

---

## 1. Problem Statement

Traditional threshold-based alerts (e.g. `error_rate > 1%`) suffer from two critical operational failures:
1. **Low Precision (Alert Fatigue)**: A short 2-minute transient network blip triggers an urgent page to an on-call engineer, even though it consumed less than 0.001% of the quarterly error budget.
2. **Poor Reset Time**: If alerting over a wide window (e.g. 1 hour) to avoid false alarms, the alert remains active and firing for an entire hour *after* the incident has been resolved, confusing responders and masking new incidents.

**Multi-Window Multi-Burn-Rate Alerting** solves both problems simultaneously:
- **Long Window (1h, 6h, 1d, 3d)** guarantees statistical significance and high precision.
- **Short Window (5m, 30m, 2h, 6h)** guarantees fast reset times (resolving in minutes once healthy).
- An alert fires **only when both windows simultaneously exceed the burn-rate threshold**.

---

## 2. Architecture Diagram

```mermaid
flowchart TD
    subgraph Client Traffic & Ingress
        LG[Load Generator\n~30 RPS] -->|HTTP GET /api/v1/resource| API[Demo API Service\n:18080]
        Admin[Chaos / Admin CLI] -->|POST /admin/faults| API
    end

    subgraph Observability Stack
        API -->|Metrics Scrape /metrics| Prom[Prometheus\n:19090]
        
        subgraph Rule Evaluation Pipeline
            Prom --> RR[Recording Rules Group\nRates: 5m, 30m, 1h, 2h, 6h, 1d, 3d, 30d\nBurn Rates & Budget Remaining]
            RR --> AR[Alerting Rules Group\nMultiwindow Combinations\nLong Window AND Short Window]
        end
    end

    subgraph Notification & Escalation
        AR -->|Firing / Resolved Alerts| AM[Alertmanager\n:19093]
        AM -->|Webhook Payload| Sink[Webhook Sink\n:18081 /alerts]
    end

    subgraph Visualization & Analytics
        Prom -->|PromQL Datasource| Grafana[Grafana Dashboard\n:13000]
        Grafana --> Panels[Panels: SLI Compliance, Budget Remaining,\nBurn Rates per Window, Latency Quantiles, Alert States]
    end
```

---

## 3. Quickstart (~5 Minutes)

### Prerequisites
- **Docker & Docker Compose** (Docker v20+ with Compose v2+)
- **Go 1.22+** (tested with Go 1.27)
- **Python 3.10+** (Python stdlib only; PyYAML included in standard dev environments)
- **promtool** (Prometheus rule validation and test runner)
- **curl, jq**

### Port Allocation (Isolated from Collisions)
- **Prometheus**: `http://localhost:19090`
- **Alertmanager**: `http://localhost:19093`
- **Grafana**: `http://localhost:13000` (anonymous admin enabled)
- **Demo API**: `http://localhost:18080`
- **Webhook Sink**: `http://localhost:18081`

### Running Tests
```bash
make test
```
Executes:
1. `promtool check rules`: Syntax validation of all rule files.
2. `promtool test rules`: Unit tests with synthetic time-series proving healthy zero-alerts, fast burn paging, slow burn ticketing, and 2-minute blip suppression.
3. `python3 scripts/gen_rules.py --check`: Code-generator drift detection.
4. `python3 scripts/validate_dashboard.py`: Grafana dashboard JSON schema and metric resolution checks.
5. `go test -v -race ./...`: Demo API service unit tests with race detection.

### Running Live End-to-End Demo
```bash
make demo
```
Spins up Docker Compose, generates background traffic, injects a 40% error rate, detects the alert transitioning to `firing` in Prometheus, verifies Alertmanager delivery to the webhook sink, resets the fault, and verifies alert resolution.

### Teardown
```bash
make clean
```

---

## 4. Multi-Burn-Rate Matrix (30-Day Window)

| Tier | Severity | Burn Rate | Long Window | Short Window | Budget Consumed | Time to Exhaustion | Action Channel |
|---|---|---|---|---|---|---|---|
| **Tier 1** | `page` | **14.4x** | 1 hour | 5 minutes | 2% in 1 hour | ~50 hours | PagerDuty Immediate |
| **Tier 2** | `page` | **6.0x** | 6 hours | 30 minutes | 5% in 6 hours | 5 days | PagerDuty Immediate |
| **Tier 3** | `ticket` | **3.0x** | 24 hours (1d) | 2 hours | 10% in 1 day | 10 days | Jira / Next Day |
| **Tier 4** | `ticket` | **1.0x** | 72 hours (3d) | 6 hours | 10% in 3 days | 30 days | Sprint Backlog |

---

## 5. What This Repository Proves

1. **Google SRE Alerting Mechanics**: Production-grade implementation of multiwindow multi-burn-rate rules avoiding alert fatigue and slow reset times.
2. **Promtool Test Engineering**: Rigorous unit testing of Prometheus alerting logic using synthetic time-series vectors (`tests/*.yml`).
3. **Infrastructure as Code & Drift Protection**: Programmatic rule generation from declarative SLO JSON specs (`scripts/gen_rules.py`) with zero-drift regression tests.
4. **Resilient Go Microservice**: High-throughput Go HTTP service exposing standard Prometheus metrics with atomic fault injection (`/admin/faults`) and thread-safe load generation.
5. **Turnkey Observability Stack**: Complete Docker Compose environment with auto-provisioned Grafana dashboards and local Alertmanager webhook sink.

---

## 6. Honest Limitations

- **Demo Scaling vs Production TSDB**: In real production, the 30-day window evaluates over a long-term TSDB (e.g. Thanos, Cortex, or VictoriaMetrics) with 1h/6h/1d/3d windows. For local interactive testing in under 90 seconds, the demo suite uses scaled windows (2m/30s) alongside the production rules.
- **Single Instance Demo**: The demo service runs a single container instance. In Kubernetes, Prometheus scrapes multiple pods using `sum by (job)` aggregation.
- **Synthetic Fault Generation**: Fault injection is performed via memory-backed flags rather than Chaos Mesh / network packet drop emulators.

---

## 7. STATUS

Real verification outcomes executed locally on **2026-10-17** on Apple Silicon (`arm64`, macOS 25.6.0, Docker 29.8.0):

### 1. `make test`
```text
promtool check rules rules/*.yml
Checking rules/availability_slo_rules.yml
  SUCCESS: 38 rules found
Checking rules/demo_slo_rules.yml
  SUCCESS: 24 rules found
Checking rules/latency_slo_rules.yml
  SUCCESS: 38 rules found
promtool test rules tests/test_*.yml
  SUCCESS
  SUCCESS
  SUCCESS
python3 scripts/gen_rules.py --check
OK: rules/availability_slo_rules.yml matches generator output.
OK: rules/latency_slo_rules.yml matches generator output.
OK: rules/demo_slo_rules.yml matches generator output.
Drift check passed: All rule files match specifications.
python3 scripts/validate_dashboard.py
Validating dashboard: /Users/nvimq/personal-projects/devsecops/slo-burn-rate-alerts/dashboards/slo_burn_rate_dashboard.json
Discovered 86 recording rule metrics in /Users/nvimq/personal-projects/devsecops/slo-burn-rate-alerts/rules
Validated 13 queries across 10 panels.
SUCCESS: Dashboard JSON is valid and all referenced metrics are resolved.
cd service && go test -v -race ./...
=== RUN   TestHealthzHandler
--- PASS: TestHealthzHandler (0.00s)
=== RUN   TestFaultInjectionAndResource
--- PASS: TestFaultInjectionAndResource (0.00s)
=== RUN   TestWebhookSinkStore
--- PASS: TestWebhookSinkStore (0.00s)
=== RUN   TestAdminFaultsJSONEndpoints
--- PASS: TestAdminFaultsJSONEndpoints (0.00s)
=== RUN   TestMetricsEndpoint
--- PASS: TestMetricsEndpoint (0.00s)
PASS
ok  	github.com/personal-projects/devsecops/slo-burn-rate-alerts/service	1.596s

==========================================
ALL TESTS PASSED: SLO rules, unit tests, drift checks, dashboard validation, and service tests are green.
==========================================
```

### 2. `make demo`
```text
[DEMO] Starting local SLO observability stack (docker compose)...
[DEMO] Services are up and healthy:
  - Demo API:     http://localhost:18080 (traffic: ~30 RPS)
  - Webhook Sink: http://localhost:18081/alerts
  - Prometheus:   http://localhost:19090
  - Alertmanager: http://localhost:19093
  - Grafana:      http://localhost:13000
[DEMO] Stage 1: Observing healthy traffic baseline (10s)...
[SUCCESS] Baseline traffic is healthy (0 alerts firing).
[DEMO] Stage 2: Injecting high error rate fault (40% errors)...
[DEMO] Stage 3: Polling Prometheus API for 'DemoAPIAvailabilityHighErrorBudgetBurnRateFastburn' entering 'firing' state...
[SUCCESS] Alert 'DemoAPIAvailabilityHighErrorBudgetBurnRateFastburn' reached FIRING state!
[DEMO] Prometheus Alert Evidence:
{
  "labels": {
    "alertname": "DemoAPIAvailabilityHighErrorBudgetBurnRateFastburn",
    "env": "demo",
    "job": "demo-api",
    "severity": "page",
    "slo": "availability",
    "tier": "demo-tier"
  },
  "state": "firing"
}
[DEMO] Verifying Alertmanager notification delivery to Webhook Sink...
[SUCCESS] Webhook sink received 1 alert notifications from Alertmanager.
[DEMO] Stage 4: Recovering system - resetting injected faults to healthy state...
[DEMO] Stage 5: Polling Prometheus API for alert resolution...
[SUCCESS] Alert 'DemoAPIAvailabilityHighErrorBudgetBurnRateFastburn' successfully RESOLVED!
[SUCCESS] End-to-End SLO Multi-Window Multi-Burn-Rate Demo Succeeded!
```

### 3. `make clean`
```text
docker compose -p slo-burn-rate down -v --remove-orphans || true
Container slo-alertmanager Removed
Container slo-grafana Removed
Container slo-prometheus Removed
Container slo-webhook-sink Removed
Container slo-demo-api Removed
Network slo-burn-rate_default Removed
rm -rf bin/ tmp/ .coverage
```
Verified that zero lingering containers or Docker networks remain.

### 4. `gitleaks detect`
- Working tree: clean (0 leaks detected)
- Git history: clean (0 leaks detected)

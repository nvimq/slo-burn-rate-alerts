# Multi-Window Multi-Burn-Rate SLO Alerting

> Reference implementation, not client code.

Demonstrates Google SRE multi-window multi-burn-rate alerting to eliminate alert fatigue and ensure fast reset times across Prometheus and Alertmanager.

---

## What This Proves

- **Blip suppression without false alarms**: Brief error spikes consume negligible budget and do not page (backed by promtool unit test `tests/test_blip_tolerance.yml`).
- **Fast alert firing during severe outages**: Catastrophic budget burns trigger paging alerts within minutes of degradation (backed by `make demo` Stage 3 and promtool unit test `tests/test_availability_rules.yml`).
- **Prompt alert reset on recovery**: Alerts resolve within minutes once error rates normalize, preventing stale paging states (backed by `make demo` Stage 5 and promtool unit test `tests/test_latency_rules.yml`).
- **Histogram-based latency burn rate calculation**: Latency SLOs evaluate quantile compliance against error budgets without relying on arbitrary averages (backed by promtool unit test `tests/test_latency_rules.yml`).
- **Zero-drift rule generation**: Committed Prometheus rules match programmatic SLO specifications without manual errors (backed by drift check in `make test`).

---

## Architecture

```mermaid
flowchart TD
    subgraph Traffic ["Traffic and Ingress"]
        LG["Load Generator (30 RPS)"] -->|HTTP GET /api/v1/resource| API["Demo API Service (:18080)"]
        Admin["Admin Client"] -->|POST /admin/faults| API
    end

    subgraph Observability ["Observability Stack"]
        API -->|Metrics scrape /metrics| Prom["Prometheus (:19090)"]
        Prom --> RR["Recording Rules (Burn Rates and Budgets)"]
        RR --> AR["Alerting Rules (Multi-Window Combinations)"]
    end

    subgraph Escalation ["Alert Delivery"]
        AR -->|Firing Alerts| AM["Alertmanager (:19093)"]
        AM -->|Webhook Payload| Sink["Webhook Sink (:18081 /alerts)"]
    end

    subgraph Visualization ["Visualization"]
        Prom -->|PromQL| Grafana["Grafana (:13000)"]
    end
```

---

## Quickstart

### Prerequisites
Verify that all required tools are installed:
```bash
make prereqs
```
Each target checks only what it uses (`scripts/check-prereqs.sh lint|test|demo`); `make prereqs` checks all of them:

- `make lint`: `go`, `golangci-lint` (v2), `promtool`, `python3`, `shellcheck`, `yamllint`, `hadolint`, `actionlint`
- `make test`: `promtool`, `python3`, `go`
- `make demo`: `docker` (with Compose plugin and running daemon), `curl`, `jq`

`docker` is not needed for lint or test.

Port allocation:
- Prometheus: `http://localhost:19090`
- Alertmanager: `http://localhost:19093`
- Grafana: `http://localhost:13000` (anonymous access enabled)
- Demo API: `http://localhost:18080`
- Webhook Sink: `http://localhost:18081`

### Running the Live Demo
Start the container stack, inject faults, and verify alert delivery:
```bash
make demo
```
Expected output:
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
[DEMO] Verifying Alertmanager notification delivery to Webhook Sink...
[SUCCESS] Webhook sink received 1 alert notifications from Alertmanager.
[DEMO] Stage 4: Recovering system - resetting injected faults to healthy state...
[DEMO] Stage 5: Polling Prometheus API for alert resolution...
[SUCCESS] Alert 'DemoAPIAvailabilityHighErrorBudgetBurnRateFastburn' successfully RESOLVED!
[SUCCESS] End-to-End SLO Multi-Window Multi-Burn-Rate Demo Succeeded!
```

### Running the Test Suite
Run rule validation, promtool unit tests, drift checks, dashboard validation, and Go unit tests:
```bash
make test
```
Expected output:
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
Validating dashboard: dashboards/slo_burn_rate_dashboard.json
Discovered 86 recording rule metrics in rules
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
ok  	github.com/nvimq/slo-burn-rate-alerts/service	1.800s

==========================================
ALL TESTS PASSED: SLO rules, unit tests, drift checks, dashboard validation, and service tests are green.
==========================================
```

### Teardown
Stop all containers, remove volumes, and remove temporary test artifacts:
```bash
make clean
```

---

## Repo Layout

```text
slo-burn-rate-alerts/
├── .golangci.yml                 # golangci-lint v2 config (CI and local version pinned to 2.13.2)
├── Makefile                      # Standard lifecycle targets (help, prereqs, lint, test, demo, clean)
├── docker-compose.yml            # Local container stack for Prometheus, Alertmanager, Grafana, API, sink
├── rules/                        # SLO recording and multi-burn-rate alerting Prometheus rules
├── tests/                        # Synthetic promtool unit test vectors with time-series fixtures
├── configs/                      # Prometheus and Alertmanager configuration files
├── provisioning/                 # Grafana datasource and dashboard provisioning specifications
├── dashboards/                   # Exported Grafana SLO burn rate dashboard JSON
├── service/                      # Go demo service with fault injection, metrics, and webhook sink
├── scripts/                      # Rule generator, dashboard validator, demo runner, and prereq checker
├── docs/                         # Architecture, mathematics guide, and operational tuning runbooks
├── .github/actions/setup-tools/  # Composite action that installs Go, promtool and linters for CI
└── .github/workflows/ci.yml      # CI: lint and test on push and pull request; Docker Compose demo only on manual dispatch
```

---

## Design Decisions

- **Multi-window pairs over single-window thresholds**: Alerting on a single window creates an unavoidable trade-off between false alarms (short window) and slow reset times (long window). Combining a long window (high precision) and a short window (fast reset) ensures alerts only fire when degradation is both severe and ongoing.
- **Scaled demo windows alongside 30-day production rules**: Evaluating a real 30-day window requires weeks of historical metrics. The repository maintains full 30-day production rule definitions in `rules/availability_slo_rules.yml` and `rules/latency_slo_rules.yml`, while providing equivalent scaled demo rules (`2m`/`30s`) in `rules/demo_slo_rules.yml` for local automated testing.
- **Programmatic rule generation with drift enforcement**: Manual authoring of multi-window PromQL expressions is error-prone. Rules are generated from declarative JSON specifications (`scripts/gen_rules.py`), and `make test` enforces that committed YAML files match generator outputs.
- **Go module namespace**: The module path is configured as `github.com/nvimq/slo-burn-rate-alerts/service`, where `nvimq` is the author's handle used as the module namespace. It can be changed at any time using `go mod edit -module <new-path>` followed by updating corresponding import paths.

---

## STATUS

| Command | Result | Date |
|---|---|---|
| `make clean` | Passed (containers stopped, networks/volumes removed) | 2026-10-17 |
| `make prereqs` (profile all) | Passed (all tools, Docker Compose and the Docker daemon detected) | 2026-10-17 |
| `make demo` | Passed (e2e demo executed in ~60s on Apple Silicon) | 2026-10-17 |
| `make test` | Passed (promtool syntax, 3 promtool test suites, drift, dashboard, Go tests) | 2026-10-17 |
| `make lint` | Passed (go vet, golangci-lint, yamllint, shellcheck, hadolint, actionlint, promtool) | 2026-10-17 |
| `gitleaks detect (tree)` | Passed (0 leaks detected) | 2026-10-17 |
| `gitleaks detect (history)` | Passed (0 leaks detected) | 2026-10-17 |
| `actionlint .github/workflows/ci.yml` | Passed (0 syntax or schema warnings) | 2026-10-17 |
| `scripts/check-prereqs.sh test` with PATH limited to `go`, `promtool` and `python3` (no docker) | Passed | 2026-10-17 |

### Not Verified

- **Full 30-day live metric accumulation**: The full 30-day production rules are verified mathematically and via synthetic time-series in promtool tests, but have not been evaluated over 30 days of real wall-clock time.
- **GitHub-hosted runner execution**: GitHub Actions workflows have been validated locally using `actionlint` and `yamllint`, but have not been executed on GitHub infrastructure.
- **Third-party escalation endpoints**: External notification channels (PagerDuty, OpsGenie, Jira) are documented as reference integration patterns but are not wired to live external SaaS accounts.

---

## Limitations

- **Demo-scaled windows are not production values**: Production 30-day SLO alerting uses 1h, 6h, 1d, and 3d windows. The interactive `make demo` runs against scaled short windows (`2m` long window, `30s` short window) to complete in ~60 seconds on a local machine (observed 59.55s on Apple Silicon).
- **Single-instance API topology**: The demo stack deploys a single container instance of the demo API service. In Kubernetes or multi-instance environments, PromQL queries must aggregate across pods using `sum by (job)`.
- **In-process fault simulation**: Fault injection is triggered via an administrative HTTP endpoint modifying memory-backed flags rather than kernel packet drops or network disruption proxies.
- **Go module author handle**: `nvimq` is the author's handle used as the Go module namespace. It can be renamed to any target repository path via `go mod edit -module`.

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.

Reference implementation, not client code.

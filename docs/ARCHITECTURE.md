# Architecture: Multi-Window Multi-Burn-Rate SLO Alerting

## 1. System Architecture Diagram

```mermaid
flowchart TD
    subgraph Client Traffic & Ingress
        LG[Load Generator\n~30 RPS] -->|HTTP GET /api/v1/resource| API[Demo API Service\n:8080]
        Admin[Chaos / Admin CLI] -->|POST /admin/faults| API
    end

    subgraph Prometheus Observability Stack
        API -->|Metrics Scrape /metrics| Prom[Prometheus\n:9090]
        
        subgraph Rule Evaluation Pipeline
            Prom --> RR[Recording Rules Group\nRates: 5m, 30m, 1h, 2h, 6h, 1d, 3d, 30d\nBurn Rates & Budget Remaining]
            RR --> AR[Alerting Rules Group\nMultiwindow Combinations\nLong Window AND Short Window]
        end
    end

    subgraph Notification & Escalation
        AR -->|Firing / Resolved Alerts| AM[Alertmanager\n:9093]
        AM -->|Webhook Payload| Sink[Webhook Sink\n:8081 /alerts]
        AM -.->|Future Integration| PD[PagerDuty / OpsGenie]
        AM -.->|Future Integration| Jira[Jira / Ticket Queue]
    end

    subgraph Visualization & Analytics
        Prom -->|PromQL Datasource| Grafana[Grafana Dashboard\n:13000]
        Grafana --> Panels[Panels: SLI Compliance, Budget Remaining,\nBurn Rates per Window, Latency Quantiles, Alert States]
    end
```

---

## 2. Component Design & Roles

### 2.1 Demo API Service (`service/main.go`)
- **Language**: Go 1.24+ (zero CGO, scratch/alpine container).
- **Core Endpoints**:
  - `GET /api/v1/resource`: Production endpoint instrumented with Prometheus counters and latency histograms.
  - `GET /healthz`: Liveness and readiness probe.
  - `POST /admin/faults`: Atomic fault injection supporting `error_rate` (0.0 to 1.0) and synthetic `latency_ms`.
  - `POST /admin/reset`: Atomic fault reset to 0% error rate and baseline latency.
  - `GET /metrics`: Standard Prometheus metrics exposition.
- **Embedded Load Generator**:
  - Can run within the API process (`DEMO_LOADGEN=true`) or as a dedicated standalone container.
  - Delivers steady, calibrated background traffic to ensure statistical validity of sliding rate windows.

### 2.2 Alertmanager Webhook Sink (`service/main.go` mode=sink)
- Acts as a local, zero-dependency notification receiver for Alertmanager webhooks.
- Receives HTTP `POST /alerts`, logs the alert event, and stores alert records in an in-memory thread-safe buffer.
- Exposes `GET /alerts` for automated verification by integration and demo scripts.

### 2.3 Prometheus Rule Engine (`rules/*.yml`)
- Evaluates rules every 2s in demo mode (or 15s in production).
- Recording rules group executes first to calculate rate vectors.
- Alerting rules group executes next, evaluating boolean vector intersections (`long_window_burn > threshold AND short_window_burn > threshold`).

### 2.4 Grafana Dashboard (`dashboards/slo_burn_rate_dashboard.json`)
- Visualizes:
  - Rolling 30-day (or demo 5-minute) availability SLI compliance.
  - Remaining error budget gauge with dynamic color thresholds.
  - Multiwindow burn rate curves with overlay lines at 1.0x, 3.0x, 6.0x, and 14.4x.
  - Request rate segmented by HTTP status code (`200`, `500`).
  - Request latency quantiles (p50, p95, p99).

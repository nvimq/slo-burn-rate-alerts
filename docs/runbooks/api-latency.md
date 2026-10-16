# Runbook: API Latency SLO Burn Rate Alert

## 1. Overview & Objective

This runbook guides on-call engineers when responding to **API Latency SLO Burn Rate Alerts**.
Our API latency objective is **99.0% of requests served in under 200 milliseconds (0.2s) over a rolling 30-day window**.

- **SLO Target**: 99.0% ($0.990$) of requests with latency $\le 200\text{ms}$
- **Error Budget**: 1.0% ($0.010$) of requests exceeding $200\text{ms}$
- **SLI Metric**: `http_request_duration_seconds_bucket{le="0.2"}` / `http_request_duration_seconds_count`
- **Error Definition**: Any request taking $> 200\text{ms}$ is an SLO "bad event"

---

## 2. Alert Tiers & Urgency

| Tier | Severity | Burn Rate | Threshold ($\text{BurnRate} \times 0.01$) | Windows | Budget Consumed | Channel |
|---|---|---|---|---|---|---|
| **Tier 1** | `page` | **14.4x** | $> 14.4\%$ slow requests | 1h & 5m | 2% in 1 hour | PagerDuty Immediate |
| **Tier 2** | `page` | **6.0x** | $> 6.0\%$ slow requests | 6h & 30m | 5% in 6 hours | PagerDuty Immediate |
| **Tier 3** | `ticket` | **3.0x** | $> 3.0\%$ slow requests | 1d & 2h | 10% in 1 day | Jira / Next Business Day |
| **Tier 4** | `ticket` | **1.0x** | $> 1.0\%$ slow requests | 3d & 6h | 10% in 3 days | Sprint Backlog |

---

## 3. Immediate Triage (< 5 Minutes for Pages)

### Step 3.1: Check Latency Quantiles
Evaluate p50, p95, p99 latency in Prometheus:
```promql
# p99 latency
histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket{job="demo-api"}[5m])))

# p95 latency
histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job="demo-api"}[5m])))

# p50 latency
histogram_quantile(0.50, sum by (le) (rate(http_request_duration_seconds_bucket{job="demo-api"}[5m])))
```

### Step 3.2: Inspect Slow Ratio Across Windows
```promql
job:slo_latency_error_ratio:rate5m{job="demo-api"}
job:slo_latency_error_ratio:rate1h{job="demo-api"}
```

### Step 3.3: Identify Slow Endpoints
```promql
topk(5, sum by (path) (rate(http_request_duration_seconds_sum{job="demo-api"}[5m]))
  / sum by (path) (rate(http_request_duration_seconds_count{job="demo-api"}[5m])))
```

---

## 4. Common Causes & Mitigations

### 1. Database Query Bottlenecks / Connection Pool Exhaustion
- **Symptom**: p99 latency spikes simultaneously across all database-backed endpoints.
- **Action**: Check DB active sessions, slow queries, and pool saturation. Increase pool size or kill long-running queries if safe.

### 2. Upstream / Third-Party Dependency Degradation
- **Symptom**: Latency concentrated on endpoints calling external microservices or third-party APIs.
- **Action**: Lower outbound timeout thresholds to fail fast; enable caching or circuit breaker fallbacks.

### 3. CPU / Memory Resource Starvation
- **Symptom**: High CPU throttling in cgroups or GC pause spikes.
- **Action**: Scale horizontal replicas:
  ```bash
  kubectl scale deployment/demo-api --replicas=12 -n production
  ```

### 4. Admin / Injected Latency Faults (Demo / Staging)
```bash
# Query injected faults
curl http://localhost:18080/admin/faults

# Reset latency faults
curl -X POST http://localhost:18080/admin/reset
```

---

## 5. Verification & Resolution

- Monitor `job:slo_latency_error_ratio:rate5m{job="demo-api"}` until it drops below $0.144$.
- Confirm the alert status changes from `firing` to resolved in Alertmanager.
- Record postmortem notes and review if cache or database indexing tuning is needed.

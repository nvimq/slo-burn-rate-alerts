# SLO Alert Tuning & Operational Best Practices

This guide describes how to customize, calibrate, and tune SLO alerting parameters for real-world production environments.

---

## 1. Choosing the Target SLO

| Target SLO | Monthly Downtime Allowed | Error Budget ($1 - SLO$) | Tier 1 (14.4x) Error Threshold | Recommended For |
|---|---|---|---|---|
| **99.0%** ("2 nines") | 7.2 hours | 1.0% ($0.01$) | 14.4% error rate | Internal tools, staging, batch APIs |
| **99.9%** ("3 nines") | 43.2 minutes | 0.1% ($0.001$) | 1.44% error rate | Standard customer-facing REST/gRPC APIs |
| **99.99%** ("4 nines") | 4.3 minutes | 0.01% ($0.0001$) | 0.144% error rate | Core payment gateways, authentication |

### Tuning Target in Rule Generator
Update `examples/slo-availability.json`:
```json
{
  "target": 0.9995,
  "window_days": 30
}
```
Run `python3 scripts/gen_rules.py --all` to regenerate rules deterministically.

---

## 2. Low-Traffic Services & Volume Filtering

### The Low Traffic Challenge
In low-traffic services (e.g. 10 requests per minute):
- In a 5-minute window (50 requests), a single transient timeout causes an error rate of $1 / 50 = 2.0\%$.
- For a 99.9% SLO ($E = 0.1\%$), $2.0\% > 1.44\%$, causing the 5m short window condition to be met on a single failed request!

### Solution: Traffic Volume Guard
Add a minimum request rate guard to the alerting expression:
```promql
(
  job:slo_error_ratio:rate1h{job="demo-api"} > (14.4 * (1 - 0.999))
  and
  job:slo_error_ratio:rate5m{job="demo-api"} > (14.4 * (1 - 0.999))
)
and
  job:slo_requests_total:rate1h{job="demo-api"} > 10
```
This ensures the alert only fires when there is sufficient statistical sample size.

---

## 3. Tuning the "for" Duration

The `for` duration controls how long the alerting condition must remain continuously true before Alertmanager transitions the alert from `PENDING` to `FIRING`:

- **Tier 1 (1h & 5m Page)**: Set `for: 2m`. Prevents paging on 30-second network blips while paging within 2–3 minutes of a catastrophic failure.
- **Tier 2 (6h & 30m Page)**: Set `for: 5m` to `15m`. Prevents paging during brief maintenance windows.
- **Tier 3 & 4 (Ticket alerts)**: Set `for: 15m` to `30m`. Ensures tickets are only cut for persistent, chronic degradation.

---

## 4. Latency SLO Tuning

When configuring histogram-based latency SLOs:
1. **Match Histogram Buckets**: Ensure Prometheus histogram bucket boundaries align with your latency target (e.g., `le="0.2"` for a 200ms SLO).
2. **Exclusion of Non-User Traffic**: Filter out healthcheck endpoints (`/healthz`, `/metrics`) that skew latency distributions:
   ```json
   "metric_total": "http_request_duration_seconds_count{job=\"demo-api\",path!~\"/healthz|/metrics\"}"
   ```

---

## 5. Transitioning from Demo to Production

In our demo environment, windows are scaled to:
- Long window: **2 minutes**
- Short window: **30 seconds**
- Evaluation interval: **2 seconds**

In production:
- Use standard Google SRE windows: **1h, 6h, 1d, 3d** (long) and **5m, 30m, 2h, 6h** (short).
- Evaluation interval: **15 seconds** to **30 seconds**.
- Maintain historical TSDB retention of at least **60 days** to support rolling 30-day window calculations.

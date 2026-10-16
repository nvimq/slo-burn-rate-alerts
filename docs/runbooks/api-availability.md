# Runbook: API Availability SLO Burn Rate Alert

## 1. Overview & Objective

This runbook guides on-call engineers when responding to **API Availability SLO Burn Rate Alerts**.
Our API availability objective is **99.9% availability over a rolling 30-day window**.

- **SLO Target**: 99.9% ($0.999$)
- **Error Budget**: 0.1% ($0.001$) of all valid incoming requests
- **Total Requests in 30d Window**: $N$
- **Max Permissible Errors**: $0.001 \times N$

A **burn rate of 1.0x** consumes exactly 100% of the 30-day error budget in 30 days.
Higher burn rates consume the budget exponentially faster and threaten SLO breach.

---

## 2. Alert Tiers & Urgency

| Tier | Severity | Burn Rate | Windows (Long & Short) | Budget Consumed | Time to 100% Exhaustion | Action Channel |
|---|---|---|---|---|---|---|
| **Tier 1** | `page` / `critical` | **14.4x** | 1 hour & 5 minutes | 2% in 1 hour | ~50 hours (2.1 days) | PagerDuty / On-call immediate page |
| **Tier 2** | `page` / `critical` | **6.0x** | 6 hours & 30 minutes | 5% in 6 hours | 5 days (120 hours) | PagerDuty / On-call immediate page |
| **Tier 3** | `ticket` / `warning` | **3.0x** | 1 day (24h) & 2 hours | 10% in 24 hours | 10 days | Jira / Issue Tracker (next business day) |
| **Tier 4** | `ticket` / `warning` | **1.0x** | 3 days (72h) & 6 hours | 10% in 3 days | 30 days | Team backlog / Sprint review |

### Why Multiwindow?
The alert only fires if **both** the long window and the short window exceed the burn rate threshold.
- The **long window** ensures statistical significance and high precision (avoiding false alarms on tiny fluctuations).
- The **short window** ensures fast reset when the problem resolves (mitigating alert fatigue after short blips).

---

## 3. Immediate Triage (< 5 Minutes for Pages)

### Step 3.1: Check Alert Labels and Scope
Inspect the alert notification to identify:
- `job`: Service name (e.g. `demo-api`)
- `tier`: Which burn rate tier triggered (e.g. `tier-1-page-1h`)
- `burn_rate`: Multiplier (e.g. `14.4x`)

### Step 3.2: Inspect Grafana Dashboard
Open the **SLO & Error Budget Dashboard**:
- Check panel: **Error Budget Remaining** (is budget dropping rapidly?).
- Check panel: **Burn Rates per Window** (1h, 5m, 6h, 30m, 1d, 3d).
- Check panel: **HTTP Request Rate & Error Ratio** by endpoint and status code (`500`, `502`, `503`, `504`).

### Step 3.3: Run Diagnostic PromQL Queries

1. **Current Error Ratio across windows**:
   ```promql
   job:slo_error_ratio:rate5m{job="demo-api"}
   job:slo_error_ratio:rate1h{job="demo-api"}
   ```

2. **Error breakdown by HTTP status code**:
   ```promql
   sum by (code) (rate(http_requests_total{job="demo-api",code=~"5.."}[5m]))
   ```

3. **Error breakdown by route / URI path**:
   ```promql
   sum by (path, code) (rate(http_requests_total{job="demo-api",code=~"5.."}[5m]))
   ```

4. **Remaining Error Budget (30-day rolling)**:
   ```promql
   job:slo_error_budget_remaining:ratio30d{job="demo-api"}
   ```

---

## 4. Mitigation Procedures

Apply the fastest safe mitigation before performing root-cause analysis:

### Action A: Rollback Recent Deployments
If errors coincided with a recent deployment:
```bash
# Example Kubernetes rollback
kubectl rollout undo deployment/demo-api -n production
kubectl rollout status deployment/demo-api -n production
```

### Action B: Scale Replicas
If 503/504 errors indicate saturation or pod crashes:
```bash
kubectl scale deployment/demo-api --replicas=10 -n production
```

### Action C: Enable Shedding / Rate Limiting
If traffic surge or bad actor is triggering cascading failures:
- Enable ingress rate-limiting annotations.
- Activate circuit-breaker on failing upstream dependencies.

### Action D: Injected Fault / Chaos Recovery
If running in staging or demo environment with active fault injection:
```bash
# Reset injected faults
curl -X POST http://localhost:18080/admin/reset
```

---

## 5. Escalation & Communication

- If Tier 1 page is unmitigated after 15 minutes: escalate to Secondary On-Call and Incident Commander.
- Announce incident in the `#incident-response` channel with current burn rate and budget consumed.
- Document timeline: alert trigger time, first mitigation attempt, stabilization time.

---

## 6. Post-Incident & Budget Accounting

1. **Verify Resolution**:
   Ensure `job:slo_error_ratio:rate5m` has dropped below `14.4 * 0.001 = 0.0144` and the alert is inactive in Prometheus/Alertmanager.
2. **Quantify Budget Consumed**:
   Record the total budget percent consumed during the incident:
   $$\Delta \text{Budget} = \text{Budget}_{\text{before}} - \text{Budget}_{\text{after}}$$
3. **Budget Freeze Policy**:
   If remaining budget < 0% (budget depleted), feature deployments are frozen until next sprint, and engineering focus shifts to reliability tasks.

# Multi-Window Multi-Burn-Rate Mathematics & Arithmetic

This document details the mathematical foundation of **Multi-Window Multi-Burn-Rate Alerting**, formulated in Chapter 5 of the *Google SRE Workbook*.

---

## 1. Fundamentals: SLI, SLO, and Error Budget

Let:
- $SLO$: Service Level Objective target ratio (e.g., $99.9\% = 0.999$).
- $T$: Evaluation window duration (e.g., $30\text{ days} = 720\text{ hours} = 43,200\text{ minutes}$).
- $E$: Error budget, defined as the maximum tolerable fraction of bad requests over window $T$:
  $$E = 1 - SLO$$
  For a $99.9\%$ SLO, $E = 1 - 0.999 = 0.001 = 0.1\%$.

If the service serves $N$ total requests during window $T$, the maximum allowable failed requests is:
$$N_{\text{error\_budget}} = E \times N$$

---

## 2. Defining Burn Rate

**Burn Rate ($B$)** is the rate at which error budget is consumed relative to the rate that would consume 100% of the budget over the full SLO period $T$.

- At **$B = 1.0$**: The service consumes exactly $100\%$ of its error budget across period $T$ (30 days). Availability is exactly $99.9\%$.
- At **$B = 2.0$**: The error budget is consumed twice as fast, exhausting 100% of the budget in $T / 2 = 15\text{ days}$.
- At **$B = 14.4$**: The budget is consumed 14.4 times faster, exhausting 100% of the budget in:
  $$t_{\text{exhaustion}} = \frac{30\text{ days}}{14.4} \approx 2.08\text{ days} \approx 50\text{ hours}$$

### Budget Consumption Over Window $W$
If an error rate burns budget at rate $B$ over a duration $W$, the fraction of the total 30-day budget consumed ($f$) is:
$$f = B \times \frac{W}{T}$$

Solving for the burn rate multiplier $B$:
$$B = \frac{f \times T}{W}$$

---

## 3. Standard Alerting Tiers (Google SRE Workbook)

Google SRE recommends 4 alerting tiers balancing response urgency against signal reliability:

| Tier | Severity | Target Budget Consumed ($f$) | Long Window ($W_{\text{long}}$) | Burn Rate ($B$) | Short Window ($W_{\text{short}}$) | Exhaustion Time |
|---|---|---|---|---|---|---|
| **Tier 1** | `page` | **2%** ($0.02$) | **1 hour** | $\frac{0.02 \times 720\text{h}}{1\text{h}} = \mathbf{14.4}$ | **5 minutes** | $\sim 50$ hours |
| **Tier 2** | `page` | **5%** ($0.05$) | **6 hours** | $\frac{0.05 \times 720\text{h}}{6\text{h}} = \mathbf{6.0}$ | **30 minutes** | $5$ days |
| **Tier 3** | `ticket` | **10%** ($0.10$) | **24 hours (1d)** | $\frac{0.10 \times 720\text{h}}{24\text{h}} = \mathbf{3.0}$ | **2 hours** | $10$ days |
| **Tier 4** | `ticket` | **10%** ($0.10$) | **72 hours (3d)** | $\frac{0.10 \times 720\text{h}}{72\text{h}} = \mathbf{1.0}$ | **6 hours** | $30$ days |

### Short Window Ratio
In all 4 tiers, the short window is chosen as:
$$W_{\text{short}} = \frac{1}{12} \times W_{\text{long}}$$
- 1 hour / 12 = 5 minutes
- 6 hours / 12 = 30 minutes
- 24 hours / 12 = 2 hours
- 72 hours / 12 = 6 hours

---

## 4. Why Single-Window Alerting Fails

### Problem A: Alerting Only on Short Windows (Low Precision)
Suppose an alert checks only `rate(5m) > 0.0144`.
- A 2-minute blip where 20 requests out of 100 fail produces a 5-minute error rate of $\approx 4\%$.
- $4\% > 1.44\%$, so the alert triggers and pages on-call.
- **Budget consumed by the blip**:
  $40 \text{ errors} / (6000 \times 720 \text{ requests in 30d}) \approx 0.0009\%$ of total 30-day budget!
- On-call was woken up for a transient glitch that consumed less than 0.001% of the budget.

### Problem B: Alerting Only on Long Windows (Poor Reset Time)
Suppose an alert checks only `rate(1h) > 0.0144`.
- A sudden 5-minute outage fails 100% of requests.
- Across 1 hour (6000 requests), 500 errors produce a 1-hour error rate of $500 / 6000 = 8.33\% > 1.44\%$.
- The outage ends completely after 5 minutes.
- **Flaw**: Because the 1-hour window looks back 60 minutes, the 1-hour error rate remains elevated above $1.44\%$ for the next **55 minutes**!
- The alert stays `firing` for nearly an hour after the system fully recovered, creating false alarms, confusion, and alert fatigue.

---

## 5. The Multiwindow Solution

Multiwindow alerting evaluates an intersection (`AND`) of both windows:
```promql
(
  job:slo_error_ratio:rate1h > (14.4 * (1 - 0.999))
  and
  job:slo_error_ratio:rate5m > (14.4 * (1 - 0.999))
)
```

1. **High Precision**: Short spikes with small error counts cannot raise the 1-hour rate above 1.44%, so transient blips do not page.
2. **Fast Reset**: Once an incident resolves, the 5-minute rate drops to 0 within 5 minutes, immediately extinguishing the alert even though the 1-hour rate is still trailing.

---

## 6. Numerical Verification Matrix

| Scenario | 5m Error Rate | 1h Error Rate | Single 5m Alert | Single 1h Alert | Multiwindow (1h & 5m) |
|---|---|---|---|---|---|
| **Healthy Traffic** | 0.0% | 0.0% | Inactive | Inactive | **Inactive** |
| **2-min Blip (20% errors)** | 8.0% | 0.67% | **Paging (False Alarm)** | Inactive | **Inactive (Protected!)** |
| **Sustained Outage (20% errors, 10m)** | 20.0% | 3.33% | Paging | Paging | **Paging (Legitimate Incident)** |
| **Post-Incident Recovery (T+6m)** | 0.0% | 3.10% | Inactive | **Paging (Trailing False Alarm)** | **Resolved (Fast Reset!)** |

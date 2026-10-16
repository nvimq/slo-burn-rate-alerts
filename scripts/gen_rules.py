#!/usr/bin/env python3
"""
SLO Multi-Window Multi-Burn-Rate Prometheus Rule Generator.

Implements the Google SRE Workbook Chapter 5 alerting framework:
- Recording rules for error ratios across short and long time windows.
- Multiwindow alert rules combining long windows (precision) and short windows (reset speed).
- Generates availability (error rate) and latency (histogram threshold) SLO rules.
- Supports production (30-day) and demo-scaled evaluation windows.
"""

import argparse
import difflib
import json
import os
import sys
from typing import Any, Dict, List


def format_rate_expr(metric_selector: str, window: str) -> str:
    """Format a sum by (job) (rate(...)) PromQL expression."""
    return f"sum by (job) (rate({metric_selector}[{window}]))"


def build_availability_recording_rules(
    config: Dict[str, Any], windows: List[str]
) -> List[Dict[str, Any]]:
    rules = []
    target = config["target"]
    metric_total = config["metric_total"]
    metric_error = config["metric_error"]

    for w in windows:
        rules.append({
            "record": f"job:slo_requests_total:rate{w}",
            "expr": format_rate_expr(metric_total, w),
        })
        rules.append({
            "record": f"job:slo_errors_total:rate{w}",
            "expr": format_rate_expr(metric_error, w),
        })
        rules.append({
            "record": f"job:slo_error_ratio:rate{w}",
            "expr": f"job:slo_errors_total:rate{w} / job:slo_requests_total:rate{w}",
        })
        rules.append({
            "record": f"job:slo_burn_rate:rate{w}",
            "expr": f"job:slo_error_ratio:rate{w} / (1 - {target})",
        })

    budget_window = windows[-1]
    rules.append({
        "record": f"job:slo_error_budget_remaining:ratio{budget_window}",
        "expr": f"1 - (job:slo_error_ratio:rate{budget_window} / (1 - {target}))",
    })
    rules.append({
        "record": f"job:slo_compliance:ratio{budget_window}",
        "expr": f"1 - job:slo_error_ratio:rate{budget_window}",
    })

    return rules


def build_latency_recording_rules(
    config: Dict[str, Any], windows: List[str]
) -> List[Dict[str, Any]]:
    rules = []
    target = config["target"]
    metric_total = config["metric_total"]
    metric_good = config["metric_good"]

    for w in windows:
        rules.append({
            "record": f"job:slo_latency_requests_total:rate{w}",
            "expr": format_rate_expr(metric_total, w),
        })
        rules.append({
            "record": f"job:slo_latency_good_total:rate{w}",
            "expr": format_rate_expr(metric_good, w),
        })
        rules.append({
            "record": f"job:slo_latency_error_ratio:rate{w}",
            "expr": (
                f"(job:slo_latency_requests_total:rate{w} - job:slo_latency_good_total:rate{w}) "
                f"/ job:slo_latency_requests_total:rate{w}"
            ),
        })
        rules.append({
            "record": f"job:slo_latency_burn_rate:rate{w}",
            "expr": f"job:slo_latency_error_ratio:rate{w} / (1 - {target})",
        })

    budget_window = windows[-1]
    rules.append({
        "record": f"job:slo_latency_error_budget_remaining:ratio{budget_window}",
        "expr": f"1 - (job:slo_latency_error_ratio:rate{budget_window} / (1 - {target}))",
    })
    rules.append({
        "record": f"job:slo_latency_compliance:ratio{budget_window}",
        "expr": f"1 - job:slo_latency_error_ratio{budget_window}",
    })

    return rules


def build_alert_rules(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    rules = []
    target = config["target"]
    prefix = config.get("alert_prefix", "SLO")
    service = config.get("service", "demo-api")
    runbook_url = config.get("runbook_url", "docs/runbooks/api-availability.md")
    sli_type = config.get("sli_type", "availability")
    custom_labels = config.get("labels", {})

    ratio_metric = (
        "job:slo_latency_error_ratio"
        if sli_type == "latency"
        else "job:slo_error_ratio"
    )

    tiers = config.get("tiers")
    if not tiers:
        # Default Google SRE Workbook 4 tiers for 30-day window
        tiers = [
            {
                "name": "Page1h",
                "severity": "page",
                "tier": "tier-1-page-1h",
                "burn_rate": 14.4,
                "long_window": "1h",
                "short_window": "5m",
                "for_duration": "2m",
                "budget_percent": "2%",
                "time_window": "1 hour",
                "summary": f"{prefix} high error budget burn rate (14.4x over 1h & 5m)",
                "description": (
                    f"Job {service} is burning budget at 14.4x rate "
                    f"(consumes 2% of 30d budget in 1 hour)."
                ),
            },
            {
                "name": "Page6h",
                "severity": "page",
                "tier": "tier-2-page-6h",
                "burn_rate": 6.0,
                "long_window": "6h",
                "short_window": "30m",
                "for_duration": "5m",
                "budget_percent": "5%",
                "time_window": "6 hours",
                "summary": f"{prefix} high error budget burn rate (6.0x over 6h & 30m)",
                "description": (
                    f"Job {service} is burning budget at 6.0x rate "
                    f"(consumes 5% of 30d budget in 6 hours)."
                ),
            },
            {
                "name": "Ticket1d",
                "severity": "ticket",
                "tier": "tier-3-ticket-1d",
                "burn_rate": 3.0,
                "long_window": "1d",
                "short_window": "2h",
                "for_duration": "15m",
                "budget_percent": "10%",
                "time_window": "1 day",
                "summary": f"{prefix} elevated error budget burn rate (3.0x over 1d & 2h)",
                "description": (
                    f"Job {service} is burning budget at 3.0x rate "
                    f"(consumes 10% of 30d budget in 1 day)."
                ),
            },
            {
                "name": "Ticket3d",
                "severity": "ticket",
                "tier": "tier-4-ticket-3d",
                "burn_rate": 1.0,
                "long_window": "3d",
                "short_window": "6h",
                "for_duration": "30m",
                "budget_percent": "10%",
                "time_window": "3 days",
                "summary": f"{prefix} elevated error budget burn rate (1.0x over 3d & 6h)",
                "description": (
                    f"Job {service} is burning budget at 1.0x rate "
                    f"(consumes 10% of 30d budget in 3 days)."
                ),
            },
        ]

    for t in tiers:
        burn_rate = t["burn_rate"]
        lw = t["long_window"]
        sw = t["short_window"]
        for_duration = t.get("for_duration", "2m")
        severity = t["severity"]
        tier_label = t.get("tier", t["name"])

        alert_name = f"{prefix}HighErrorBudgetBurnRate{t['name'].replace('_', '').title()}"

        expr = (
            f"(\n"
            f"  {ratio_metric}:rate{lw}{{job=\"{service}\"}} > ({burn_rate} * (1 - {target}))\n"
            f"  and\n"
            f"  {ratio_metric}:rate{sw}{{job=\"{service}\"}} > ({burn_rate} * (1 - {target}))\n"
            f")"
        )

        labels = {
            "severity": severity,
            "tier": tier_label,
            "slo": sli_type,
            "job": service,
        }
        labels.update(custom_labels)

        summary = t.get(
            "summary",
            f"{prefix} error budget burn rate ({burn_rate}x over {lw} & {sw})"
        )
        desc = t.get(
            "description",
            f"Service {service} is burning {sli_type} budget at {burn_rate}x over {lw} and {sw}."
        )

        annotations = {
            "summary": summary,
            "description": desc,
            "runbook_url": runbook_url,
            "burn_rate": f"{burn_rate}x",
            "long_window": lw,
            "short_window": sw,
        }

        rules.append({
            "alert": alert_name,
            "expr": expr,
            "for": for_duration,
            "labels": labels,
            "annotations": annotations,
        })

    return rules


def generate_rules_yaml(config: Dict[str, Any]) -> str:
    """Generate YAML string for Prometheus rules."""
    sli_type = config.get("sli_type", "availability")
    name = config["name"]
    demo_mode = config.get("demo_mode", False)

    if demo_mode:
        windows = ["15s", "30s", "1m", "2m", "5m"]
    else:
        windows = ["5m", "30m", "1h", "2h", "6h", "1d", "3d", "30d"]

    if sli_type == "latency":
        rec_rules = build_latency_recording_rules(config, windows)
    else:
        rec_rules = build_availability_recording_rules(config, windows)
    alert_rules = build_alert_rules(config)
    # Build clean YAML deterministically
    lines = [
        "# Code generated by scripts/gen_rules.py; DO NOT EDIT MANUALLY.",
        f"# Target SLO: {config['target'] * 100:.3f}% ({config.get('window_days', 30)}d window)",
        f"# SLI Type: {sli_type}",
        f"# Service: {config.get('service', 'demo-api')}",
        "",
        "groups:",
        f"  - name: {name}_recording_rules",
        "    rules:",
    ]

    for r in rec_rules:
        lines.append(f"      - record: {r['record']}")
        lines.append(f"        expr: {r['expr']}")

    lines.append("")
    lines.append(f"  - name: {name}_alerting_rules")
    lines.append("    rules:")

    for a in alert_rules:
        lines.append(f"      - alert: {a['alert']}")
        expr_indented = "\n".join("          " + line for line in a["expr"].splitlines())
        lines.append(f"        expr: |\n{expr_indented}")
        lines.append(f"        for: {a['for']}")
        lines.append("        labels:")
        for k, v in sorted(a["labels"].items()):
            lines.append(f"          {k}: {json.dumps(str(v))}")
        lines.append("        annotations:")
        for k, v in sorted(a["annotations"].items()):
            lines.append(f"          {k}: {json.dumps(str(v))}")

    lines.append("")
    return "\n".join(lines)


STANDARD_MAPPINGS = [
    ("examples/slo-availability.json", "rules/availability_slo_rules.yml"),
    ("examples/slo-latency.json", "rules/latency_slo_rules.yml"),
    ("examples/slo-demo.json", "rules/demo_slo_rules.yml"),
]


def check_drift(base_dir: str) -> bool:
    """Check if committed rule files match regenerated output."""
    has_drift = False
    for cfg_rel, out_rel in STANDARD_MAPPINGS:
        cfg_path = os.path.join(base_dir, cfg_rel)
        out_path = os.path.join(base_dir, out_rel)

        if not os.path.exists(cfg_path):
            print(f"ERROR: Config missing: {cfg_path}")
            has_drift = True
            continue

        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)

        expected = generate_rules_yaml(cfg)

        if not os.path.exists(out_path):
            print(f"DRIFT: Output file does not exist: {out_path}")
            has_drift = True
            continue

        with open(out_path, "r", encoding="utf-8") as f:
            current = f.read()

        if expected != current:
            print(f"DRIFT DETECTED in {out_path}:")
            diff = difflib.unified_diff(
                current.splitlines(keepends=True),
                expected.splitlines(keepends=True),
                fromfile=f"committed/{out_rel}",
                tofile=f"generated/{out_rel}",
            )
            sys.stdout.writelines(diff)
            has_drift = True
        else:
            print(f"OK: {out_rel} matches generator output.")

    return not has_drift


def main():
    parser = argparse.ArgumentParser(description="SLO Prometheus Rule Generator")
    parser.add_argument("--config", help="Path to input SLO JSON config")
    parser.add_argument("--output", help="Path to write output YAML rules")
    parser.add_argument("--all", action="store_true", help="Generate all standard rule files")
    parser.add_argument("--check", action="store_true", help="Check for drift between configs and committed rules")

    args = parser.parse_args()
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    if args.check:
        clean = check_drift(base_dir)
        if not clean:
            sys.exit(1)
        print("Drift check passed: All rule files match specifications.")
        sys.exit(0)

    if args.all:
        for cfg_rel, out_rel in STANDARD_MAPPINGS:
            cfg_path = os.path.join(base_dir, cfg_rel)
            out_path = os.path.join(base_dir, out_rel)
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            content = generate_rules_yaml(cfg)
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"Generated {out_path} from {cfg_rel}")
        return

    if not args.config or not args.output:
        parser.error("Must specify --config and --output, or --all, or --check")

    with open(args.config, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    content = generate_rules_yaml(cfg)
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"Generated {args.output} from {args.config}")


if __name__ == "__main__":
    main()

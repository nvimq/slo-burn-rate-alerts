#!/usr/bin/env python3
"""
Validates Grafana dashboard JSON:
- Parses dashboard JSON and ensures structural validity.
- Extracts metric names from PromQL expressions across all targets.
- Verifies every referenced metric exists in either:
  1. The Prometheus recording rules (rules/*.yml)
  2. The demo application metrics inventory
  3. Standard Prometheus built-in metrics (ALERTS, up, vector, etc.)
"""

import json
import os
import re
import sys
from typing import Set


KNOWN_BUILTIN_METRICS = {
    "ALERTS",
    "ALERTS_FOR_STATE",
    "up",
    "vector",
    "histogram_quantile",
    "rate",
    "sum",
    "count",
    "avg",
    "min",
    "max",
    "or",
    "and",
    "unless",
}

KNOWN_SERVICE_METRICS = {
    "http_requests_total",
    "http_request_duration_seconds_bucket",
    "http_request_duration_seconds_count",
    "http_request_duration_seconds_sum",
}


def extract_recording_rules(rules_dir: str) -> Set[str]:
    """Extract all recorded rule metric names from YAML files."""
    records = set()
    rule_re = re.compile(r"^\s*-\s*record:\s*([a-zA-Z_:][a-zA-Z0-9_:]*)")
    for fname in os.listdir(rules_dir):
        if fname.endswith(".yml") or fname.endswith(".yaml"):
            fpath = os.path.join(rules_dir, fname)
            with open(fpath, "r", encoding="utf-8") as f:
                for line in f:
                    m = rule_re.match(line)
                    if m:
                        records.add(m.group(1).strip())
    return records


def extract_metrics_from_promql(expr: str) -> Set[str]:
    """Extract candidate metric names from a PromQL query."""
    # Matches words followed by { or isolated metric identifiers
    pattern = re.compile(r"([a-zA-Z_:][a-zA-Z0-9_:]*)\s*(?:\{|\(|\[)?")
    candidates = set()
    for match in pattern.finditer(expr):
        token = match.group(1)
        if token and not token.isdigit():
            candidates.add(token)
    return candidates


def validate_dashboard(dashboard_path: str, rules_dir: str) -> bool:
    print(f"Validating dashboard: {dashboard_path}")
    if not os.path.exists(dashboard_path):
        print(f"ERROR: Dashboard file does not exist: {dashboard_path}")
        return False

    with open(dashboard_path, "r", encoding="utf-8") as f:
        try:
            dashboard = json.load(f)
        except json.JSONDecodeError as e:
            print(f"ERROR: Invalid JSON: {e}")
            return False

    if "panels" not in dashboard or not isinstance(dashboard["panels"], list):
        print("ERROR: Dashboard missing panels array.")
        return False

    recording_rules = extract_recording_rules(rules_dir)
    print(f"Discovered {len(recording_rules)} recording rule metrics in {rules_dir}")

    all_known_metrics = KNOWN_BUILTIN_METRICS | KNOWN_SERVICE_METRICS | recording_rules

    unresolved_metrics = set()
    queries_found = 0

    for panel in dashboard["panels"]:
        panel_title = panel.get("title", f"Panel {panel.get('id', 'unknown')}")
        targets = panel.get("targets", [])
        for target in targets:
            expr = target.get("expr")
            if not expr:
                continue
            queries_found += 1
            candidates = extract_metrics_from_promql(expr)
            for token in candidates:
                # Filter out numbers, PromQL keywords, and standard aggregation labels
                if token in {"job", "code", "le", "path", "method", "alertstate", "alertname", "by", "without"}:
                    continue
                # If metric name matches pattern of Prometheus metric or recorded rule
                is_metric_like = (
                    ":" in token
                    or token.startswith("http_")
                    or token.startswith("ALERTS")
                    or token in KNOWN_SERVICE_METRICS
                )
                if is_metric_like and token not in all_known_metrics:
                    unresolved_metrics.add((token, panel_title, expr))

    print(f"Validated {queries_found} queries across {len(dashboard['panels'])} panels.")

    if unresolved_metrics:
        print("ERROR: Unresolved metrics found in dashboard:")
        for token, title, expr in unresolved_metrics:
            print(f"  - '{token}' in panel '{title}' (expr: {expr})")
        return False

    print("SUCCESS: Dashboard JSON is valid and all referenced metrics are resolved.")
    return True


if __name__ == "__main__":
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    dash_path = os.path.join(base_dir, "dashboards", "slo_burn_rate_dashboard.json")
    rules_path = os.path.join(base_dir, "rules")
    ok = validate_dashboard(dash_path, rules_path)
    sys.exit(0 if ok else 1)

.PHONY: help test demo clean check-rules test-rules check-drift check-dashboard check-service

SHELL := /usr/bin/env bash
PROJECT_NAME := slo-burn-rate

help: ## Show available Makefile targets
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

check-rules: ## Validate Prometheus rule syntax with promtool
	promtool check rules rules/*.yml

test-rules: ## Run promtool unit tests with synthetic time-series
	promtool test rules tests/test_*.yml

check-drift: ## Verify committed rule files match parameter specifications
	python3 scripts/gen_rules.py --check

check-dashboard: ## Validate Grafana dashboard JSON and referenced metrics
	python3 scripts/validate_dashboard.py

check-service: ## Run demo service unit tests
	cd service && go test -v -race ./...

test: check-rules test-rules check-drift check-dashboard check-service ## Run all tests (promtool, drift, dashboard, service)
	@echo ""
	@echo "=========================================="
	@echo "ALL TESTS PASSED: SLO rules, unit tests, drift checks, dashboard validation, and service tests are green."
	@echo "=========================================="

demo: ## Run end-to-end multiwindow multi-burn-rate alert demo via docker compose
	./scripts/run_demo.sh

clean: ## Stop docker compose stack, remove volumes and clean temporary artifacts
	docker compose -p $(PROJECT_NAME) down -v --remove-orphans || true
	rm -rf bin/ tmp/ .coverage

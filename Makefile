.DEFAULT_GOAL := help

.PHONY: help prereqs prereqs-lint prereqs-test prereqs-demo test demo lint clean check-rules test-rules check-drift check-dashboard check-service lint-go lint-yaml lint-scripts lint-docker lint-workflows

SHELL := /usr/bin/env bash
PROJECT_NAME := slo-burn-rate

help: ## Show available Makefile targets
	@awk -F ':.*## ' '/^[a-zA-Z0-9_-]+:.*## / { printf "%-16s - %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

prereqs: ## Check every tool used by lint, test and demo
	@./scripts/check-prereqs.sh all

prereqs-lint prereqs-test prereqs-demo: prereqs-%:
	@./scripts/check-prereqs.sh $*

check-rules: ## Validate Prometheus rule syntax with promtool
	promtool check rules rules/*.yml

test-rules: ## Run promtool unit tests with synthetic time-series
	promtool test rules tests/test_*.yml

check-drift: ## Verify committed rule files match parameter specifications
	python3 scripts/gen_rules.py --check

check-dashboard: ## Validate Grafana dashboard JSON and referenced metrics
	python3 scripts/validate_dashboard.py

check-service: ## Run demo service unit tests with race detector
	cd service && go test -v -race ./...

lint-go: ## Run go vet and golangci-lint on Go services
	cd service && go vet ./...
	cd service && golangci-lint run ./...

lint-yaml: ## Run yamllint on rules, compose, and config files
	yamllint -s docker-compose.yml configs/ provisioning/ rules/ tests/ .github/

lint-scripts: ## Run shellcheck on bash scripts
	shellcheck scripts/*.sh

lint-docker: ## Run hadolint on Dockerfiles
	hadolint service/Dockerfile

lint-workflows: ## Run actionlint on GitHub Actions workflows
	actionlint .github/workflows/ci.yml

lint: prereqs-lint lint-go lint-yaml lint-scripts lint-docker lint-workflows check-rules check-dashboard ## Run all linters (Go, YAML, scripts, Dockerfile, workflows, promtool)
	@echo ""
	@echo "=========================================="
	@echo "ALL LINTERS PASSED"
	@echo "=========================================="

test: prereqs-test check-rules test-rules check-drift check-dashboard check-service ## Run all tests (promtool, drift, dashboard, service)
	@echo ""
	@echo "=========================================="
	@echo "ALL TESTS PASSED: SLO rules, unit tests, drift checks, dashboard validation, and service tests are green."
	@echo "=========================================="

demo: prereqs-demo ## Run end-to-end multiwindow multi-burn-rate alert demo via docker compose
	./scripts/run_demo.sh

clean: ## Stop docker compose stack, remove volumes and clean temporary artifacts
	docker compose -p $(PROJECT_NAME) down -v --remove-orphans || true
	rm -rf bin/ tmp/ .coverage

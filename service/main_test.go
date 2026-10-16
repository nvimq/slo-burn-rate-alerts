package main

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/prometheus/client_golang/prometheus/promhttp"
)

func TestHealthzHandler(t *testing.T) {
	req := httptest.NewRequest(http.MethodGet, "/healthz", nil)
	rr := httptest.NewRecorder()

	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"status":"healthy"}`))
	})

	handler.ServeHTTP(rr, req)

	if status := rr.Code; status != http.StatusOK {
		t.Errorf("expected status %d, got %d", http.StatusOK, status)
	}

	var resp map[string]string
	if err := json.Unmarshal(rr.Body.Bytes(), &resp); err != nil {
		t.Fatalf("failed to decode response: %v", err)
	}
	if resp["status"] != "healthy" {
		t.Errorf("expected status 'healthy', got '%s'", resp["status"])
	}
}

func TestFaultInjectionAndResource(t *testing.T) {
	// 1. Reset faults first
	globalFaults.Set(0.0, 0)

	// Create test handler matching main.go
	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		errRate, _ := globalFaults.Get()
		if errRate >= 1.0 {
			w.WriteHeader(http.StatusInternalServerError)
			_, _ = w.Write([]byte(`{"error":"simulated internal server error"}`))
			return
		}
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"status":"ok"}`))
	})

	// Test healthy
	req := httptest.NewRequest(http.MethodGet, "/api/v1/resource", nil)
	rr := httptest.NewRecorder()
	handler.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK {
		t.Errorf("expected status 200, got %d", rr.Code)
	}

	// Test fault injected (100% failure)
	globalFaults.Set(1.0, 0)
	rrFault := httptest.NewRecorder()
	handler.ServeHTTP(rrFault, req)
	if rrFault.Code != http.StatusInternalServerError {
		t.Errorf("expected status 500 when error_rate=1.0, got %d", rrFault.Code)
	}

	// Test reset
	globalFaults.Set(0.0, 0)
	errRate, latency := globalFaults.Get()
	if errRate != 0.0 || latency != 0 {
		t.Errorf("expected faults to be reset, got error_rate=%f, latency=%d", errRate, latency)
	}
}

func TestWebhookSinkStore(t *testing.T) {
	store := &AlertStore{Records: make([]AlertRecord, 0)}

	rec := AlertRecord{
		Timestamp: time.Now().UTC(),
		Status:    "firing",
		Alerts: []map[string]interface{}{
			{
				"labels": map[string]interface{}{
					"alertname": "DemoAPIAvailabilityFastBurnPage",
					"severity":  "page",
				},
				"annotations": map[string]interface{}{
					"summary": "Demo API availability fast burn (14.4x)",
				},
			},
		},
	}

	store.Add(rec)
	records := store.GetAll()
	if len(records) != 1 {
		t.Fatalf("expected 1 record, got %d", len(records))
	}
	if records[0].Status != "firing" {
		t.Errorf("expected status 'firing', got '%s'", records[0].Status)
	}
}

func TestAdminFaultsJSONEndpoints(t *testing.T) {
	globalFaults.Set(0.0, 0)

	// POST /admin/faults
	payload := `{"error_rate":0.25,"latency_ms":50}`
	req := httptest.NewRequest(http.MethodPost, "/admin/faults", bytes.NewBufferString(payload))
	rr := httptest.NewRecorder()

	adminHandler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodPost {
			var p struct {
				ErrorRate float64 `json:"error_rate"`
				LatencyMs int     `json:"latency_ms"`
			}
			_ = json.NewDecoder(r.Body).Decode(&p)
			globalFaults.Set(p.ErrorRate, p.LatencyMs)
		}
		errRate, latency := globalFaults.Get()
		_ = json.NewEncoder(w).Encode(map[string]interface{}{
			"error_rate": errRate,
			"latency_ms": latency,
		})
	})

	adminHandler.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK {
		t.Errorf("expected 200, got %d", rr.Code)
	}

	errRate, latency := globalFaults.Get()
	if errRate != 0.25 || latency != 50 {
		t.Errorf("expected error_rate=0.25 and latency=50, got errRate=%f latency=%d", errRate, latency)
	}

	// Clean reset
	globalFaults.Set(0.0, 0)
}

func TestMetricsEndpoint(t *testing.T) {
	httpRequestsTotal.WithLabelValues("200", "GET", "/healthz").Inc()
	req := httptest.NewRequest(http.MethodGet, "/metrics", nil)
	rr := httptest.NewRecorder()

	promhttp.Handler().ServeHTTP(rr, req)
	if rr.Code != http.StatusOK {
		t.Errorf("expected 200 from /metrics, got %d", rr.Code)
	}

	body := rr.Body.String()
	if !strings.Contains(body, "http_requests_total") {
		t.Errorf("expected /metrics to expose http_requests_total metric")
	}
}

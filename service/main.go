package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"math/rand/v2"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"sync"
	"syscall"
	"time"

	"github.com/prometheus/client_golang/prometheus"
	"github.com/prometheus/client_golang/prometheus/promhttp"
)

// Metrics definitions
var (
	httpRequestsTotal = prometheus.NewCounterVec(
		prometheus.CounterOpts{
			Name: "http_requests_total",
			Help: "Total number of HTTP requests processed, partitioned by status code, method, and path.",
		},
		[]string{"code", "method", "path"},
	)

	httpRequestDuration = prometheus.NewHistogramVec(
		prometheus.HistogramOpts{
			Name:    "http_request_duration_seconds",
			Help:    "Histogram of response latency for HTTP requests in seconds.",
			Buckets: []float64{0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0},
		},
		[]string{"method", "path"},
	)
)

func init() {
	prometheus.MustRegister(httpRequestsTotal)
	prometheus.MustRegister(httpRequestDuration)
}

// FaultConfig controls dynamic fault injection
type FaultConfig struct {
	sync.RWMutex
	ErrorRate float64 `json:"error_rate"` // 0.0 to 1.0
	LatencyMs int     `json:"latency_ms"` // extra latency in ms
}

var globalFaults = &FaultConfig{}

func (f *FaultConfig) Set(errRate float64, latencyMs int) {
	f.Lock()
	defer f.Unlock()
	f.ErrorRate = errRate
	f.LatencyMs = latencyMs
}

func (f *FaultConfig) Get() (float64, int) {
	f.RLock()
	defer f.RUnlock()
	return f.ErrorRate, f.LatencyMs
}

// AlertRecord holds Alertmanager webhook payloads
type AlertRecord struct {
	Timestamp time.Time              `json:"timestamp"`
	Status    string                 `json:"status"` // firing or resolved
	Alerts    []map[string]interface{} `json:"alerts"`
}

type AlertStore struct {
	sync.RWMutex
	Records []AlertRecord `json:"records"`
}

var globalAlertStore = &AlertStore{Records: make([]AlertRecord, 0)}

func (s *AlertStore) Add(rec AlertRecord) {
	s.Lock()
	defer s.Unlock()
	s.Records = append(s.Records, rec)
}

func (s *AlertStore) GetAll() []AlertRecord {
	s.RLock()
	defer s.RUnlock()
	copied := make([]AlertRecord, len(s.Records))
	copy(copied, s.Records)
	return copied
}

func main() {
	var (
		mode       = flag.String("mode", getEnv("MODE", "api"), "Run mode: api, sink, or loadgen")
		port       = flag.String("port", getEnv("PORT", "8080"), "Listen port")
		targetURL  = flag.String("target", getEnv("TARGET_URL", "http://localhost:8080/api/v1/resource"), "Loadgen target URL")
		rps        = flag.Int("rps", getEnvInt("RPS", 25), "Loadgen requests per second")
		runLoadgen = flag.Bool("loadgen", getEnvBool("DEMO_LOADGEN", false), "Run background load generator in api mode")
	)
	flag.Parse()

	log.Printf("Starting slo-burn-rate service in mode: %s", *mode)

	ctx, cancel := context.WithCancel(context.Background())
	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, os.Interrupt, syscall.SIGTERM)

	go func() {
		<-sigCh
		log.Println("Received termination signal, shutting down...")
		cancel()
	}()

	switch *mode {
	case "api":
		runAPIServer(ctx, *port, *runLoadgen, *rps)
	case "sink":
		runWebhookSink(ctx, *port)
	case "loadgen":
		runLoadGenerator(ctx, *targetURL, *rps)
	default:
		log.Fatalf("Unknown mode: %s (expected api, sink, or loadgen)", *mode)
	}
}

func runAPIServer(ctx context.Context, port string, startLoadgen bool, rps int) {
	mux := http.NewServeMux()

	mux.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"status":"healthy"}`))
	})

	mux.HandleFunc("/api/v1/resource", func(w http.ResponseWriter, r *http.Request) {
		start := time.Now()
		path := "/api/v1/resource"
		method := r.Method

		errRate, latencyMs := globalFaults.Get()

		if latencyMs > 0 {
			time.Sleep(time.Duration(latencyMs) * time.Millisecond)
		}

		duration := time.Since(start).Seconds()
		httpRequestDuration.WithLabelValues(method, path).Observe(duration)

		// Decide whether to fail
		statusCode := http.StatusOK
		if errRate > 0 && rand.Float64() < errRate {
			statusCode = http.StatusInternalServerError
		}

		httpRequestsTotal.WithLabelValues(strconv.Itoa(statusCode), method, path).Inc()

		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(statusCode)
		if statusCode == http.StatusOK {
			_, _ = w.Write([]byte(fmt.Sprintf(`{"status":"ok","timestamp":"%s"}`, time.Now().UTC().Format(time.RFC3339))))
		} else {
			_, _ = w.Write([]byte(`{"error":"simulated internal server error"}`))
		}
	})

	mux.HandleFunc("/admin/faults", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.Method == http.MethodPost {
			var payload struct {
				ErrorRate float64 `json:"error_rate"`
				LatencyMs int     `json:"latency_ms"`
			}
			if err := json.NewDecoder(r.Body).Decode(&payload); err != nil {
				w.WriteHeader(http.StatusBadRequest)
				_, _ = w.Write([]byte(fmt.Sprintf(`{"error":"%s"}`, err.Error())))
				return
			}
			globalFaults.Set(payload.ErrorRate, payload.LatencyMs)
			log.Printf("Admin updated faults: error_rate=%.2f latency_ms=%d", payload.ErrorRate, payload.LatencyMs)
		}

		errRate, latencyMs := globalFaults.Get()
		_ = json.NewEncoder(w).Encode(map[string]interface{}{
			"error_rate": errRate,
			"latency_ms": latencyMs,
		})
	})

	mux.HandleFunc("/admin/reset", func(w http.ResponseWriter, r *http.Request) {
		globalFaults.Set(0.0, 0)
		log.Println("Admin reset all injected faults.")
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]interface{}{
			"status":     "reset",
			"error_rate": 0.0,
			"latency_ms": 0,
		})
	})

	mux.Handle("/metrics", promhttp.Handler())

	server := &http.Server{
		Addr:    ":" + port,
		Handler: mux,
	}

	if startLoadgen {
		log.Printf("Starting internal load generator at %d RPS", rps)
		go runLoadGenerator(ctx, fmt.Sprintf("http://127.0.0.1:%s/api/v1/resource", port), rps)
	}

	go func() {
		<-ctx.Done()
		shutdownCtx, sCancel := context.WithTimeout(context.Background(), 3*time.Second)
		defer sCancel()
		_ = server.Shutdown(shutdownCtx)
	}()

	log.Printf("API Server listening on :%s", port)
	if err := server.ListenAndServe(); err != nil && err != http.ErrServerClosed {
		log.Fatalf("Server error: %s", err)
	}
}

func runWebhookSink(ctx context.Context, port string) {
	mux := http.NewServeMux()

	mux.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"status":"ok"}`))
	})

	mux.HandleFunc("/alerts", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.Method == http.MethodPost {
			var payload struct {
				Status string                   `json:"status"`
				Alerts []map[string]interface{} `json:"alerts"`
			}
			if err := json.NewDecoder(r.Body).Decode(&payload); err != nil {
				w.WriteHeader(http.StatusBadRequest)
				_, _ = w.Write([]byte(fmt.Sprintf(`{"error":"%s"}`, err.Error())))
				return
			}

			rec := AlertRecord{
				Timestamp: time.Now().UTC(),
				Status:    payload.Status,
				Alerts:    payload.Alerts,
			}
			globalAlertStore.Add(rec)

			log.Printf("Webhook received alert notification: status=%s alert_count=%d", payload.Status, len(payload.Alerts))
			for _, a := range payload.Alerts {
				labels, _ := a["labels"].(map[string]interface{})
				log.Printf("  -> Alert [%s] labels=%v", payload.Status, labels)
			}
			w.WriteHeader(http.StatusOK)
			_, _ = w.Write([]byte(`{"status":"recorded"}`))
			return
		}

		// GET /alerts returns all recorded alerts
		records := globalAlertStore.GetAll()
		_ = json.NewEncoder(w).Encode(records)
	})

	server := &http.Server{
		Addr:    ":" + port,
		Handler: mux,
	}

	go func() {
		<-ctx.Done()
		shutdownCtx, sCancel := context.WithTimeout(context.Background(), 3*time.Second)
		defer sCancel()
		_ = server.Shutdown(shutdownCtx)
	}()

	log.Printf("Alertmanager Webhook Sink listening on :%s", port)
	if err := server.ListenAndServe(); err != nil && err != http.ErrServerClosed {
		log.Fatalf("Sink error: %s", err)
	}
}

func runLoadGenerator(ctx context.Context, target string, rps int) {
	if rps <= 0 {
		rps = 10
	}
	interval := time.Second / time.Duration(rps)
	ticker := time.NewTicker(interval)
	defer ticker.Stop()

	client := &http.Client{Timeout: 2 * time.Second}
	log.Printf("Load generator sending requests to %s at %d RPS", target, rps)

	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			go func() {
				resp, err := client.Get(target)
				if err != nil {
					return
				}
				_ = resp.Body.Close()
			}()
		}
	}
}

func getEnv(key, defaultVal string) string {
	if val := os.Getenv(key); val != "" {
		return val
	}
	return defaultVal
}

func getEnvInt(key string, defaultVal int) int {
	if val := os.Getenv(key); val != "" {
		if i, err := strconv.Atoi(val); err == nil {
			return i
		}
	}
	return defaultVal
}

func getEnvBool(key string, defaultVal bool) bool {
	if val := os.Getenv(key); val != "" {
		if b, err := strconv.ParseBool(val); err == nil {
			return b
		}
	}
	return defaultVal
}

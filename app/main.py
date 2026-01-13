import time
import random
from typing import Optional

from fastapi import FastAPI, Response, Request
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST

APP_NAME = "sre-lab-api"

app = FastAPI(title=APP_NAME)

# --- Prometheus metrics ---
REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "path", "status"]
)

REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["path"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.2, 0.35, 0.5, 0.75, 1, 2, 3, 5, 8)
)

FAIL_MODE = Gauge(
    "app_fail_mode",
    "Fail mode enabled (1) or disabled (0)"
)

# Simple in-memory switch for failures
_state = {
    "fail_enabled": False,
    "error_rate": 0.0,     # 0.0 to 1.0
    "extra_latency_s": 0.0 # seconds
}


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    path = request.url.path
    method = request.method

    start = time.perf_counter()
    status_code = 500

    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        elapsed = time.perf_counter() - start
        REQUEST_LATENCY.labels(path=path).observe(elapsed)
        REQUESTS_TOTAL.labels(method=method, path=path, status=str(status_code)).inc()


@app.get("/health")
def health():
    return {"status": "ok", "app": APP_NAME, "fail_mode": _state["fail_enabled"]}


@app.get("/work")
def work(
    ms: Optional[int] = 30,
):
    """
    Simulates a normal endpoint that does some work.
    Add controlled latency and errors when fail mode is enabled.
    """
    # Baseline work time
    base = max(0, ms) / 1000.0

    # Add extra latency when fail-mode enabled
    if _state["fail_enabled"] and _state["extra_latency_s"] > 0:
        time.sleep(_state["extra_latency_s"])

    # Simulate normal work
    time.sleep(base)

    # Simulate error rate when fail-mode enabled
    if _state["fail_enabled"] and _state["error_rate"] > 0:
        if random.random() < _state["error_rate"]:
            return Response(
                content='{"error":"simulated failure"}',
                media_type="application/json",
                status_code=500
            )

    return {"ok": True, "work_ms": ms, "fail_mode": _state["fail_enabled"]}


@app.post("/fail/enable")
def enable_fail_mode(error_rate: float = 0.3, extra_latency_s: float = 0.5):
    """
    Turns on fail mode.
    - error_rate: probability [0..1] of returning 500 on /work
    - extra_latency_s: fixed extra latency in seconds for /work
    """
    _state["fail_enabled"] = True
    _state["error_rate"] = min(max(error_rate, 0.0), 1.0)
    _state["extra_latency_s"] = max(extra_latency_s, 0.0)
    FAIL_MODE.set(1)
    return {"fail_enabled": True, "error_rate": _state["error_rate"], "extra_latency_s": _state["extra_latency_s"]}


@app.post("/fail/disable")
def disable_fail_mode():
    _state["fail_enabled"] = False
    _state["error_rate"] = 0.0
    _state["extra_latency_s"] = 0.0
    FAIL_MODE.set(0)
    return {"fail_enabled": False}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

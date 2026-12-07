"""Operational endpoints: liveness, readiness and Prometheus metrics."""

import json
import math
import tempfile

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from myportfolio.config import Settings
from myportfolio.db.bootstrap import is_ready
from myportfolio.observability.metrics import Metrics

router = APIRouter(tags=["ops"])

PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"


def _data_dir_writable(settings: Settings) -> bool:
    try:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=settings.data_dir):
            pass
    except OSError:
        return False
    return True


@router.get("/health")
async def health(request: Request) -> dict[str, str]:
    """Liveness: the process is up. Never touches dependencies."""
    return {"status": "ok", "version": request.app.state.settings.version}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    """Readiness: dependencies needed to serve traffic are usable."""
    checks = {"data_dir": _data_dir_writable(request.app.state.settings)}
    engine = getattr(request.app.state, "db", None)
    if engine is not None:
        checks["database"] = is_ready(engine)
    ok = all(checks.values())
    return JSONResponse(
        {"status": "ready" if ok else "not_ready", "checks": checks},
        status_code=200 if ok else 503,
    )


MAX_BEACON_BYTES = 512


@router.post("/api/telemetry/vitals", include_in_schema=False, status_code=204)
async def vitals(request: Request) -> Response:
    """Web Vitals beacon: a tiny JSON sample, kept only as a histogram bucket."""
    body = await request.body()
    if len(body) > MAX_BEACON_BYTES:
        return Response(status_code=413)
    try:
        sample = json.loads(body)
        name, value, path = str(sample["name"]).lower(), float(sample["value"]), str(sample["path"])
    except (ValueError, KeyError, TypeError):
        return Response(status_code=400)
    metrics_registry: Metrics = request.app.state.metrics
    ok = math.isfinite(value) and metrics_registry.observe_vital(name, path, value)
    return Response(status_code=204 if ok else 400)


@router.get("/metrics", include_in_schema=False)
async def metrics(request: Request) -> Response:
    metrics_registry: Metrics = request.app.state.metrics
    return Response(metrics_registry.render(), media_type=PROMETHEUS_CONTENT_TYPE)

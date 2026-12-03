"""Prometheus metrics, kept in a per-app registry so tests and multiple apps never clash."""

from collections.abc import Callable

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.gc_collector import GCCollector
from prometheus_client.platform_collector import PlatformCollector
from prometheus_client.process_collector import ProcessCollector

# Web Vitals: LCP/FCP/TTFB/INP are seconds, CLS is a unitless score.
VITAL_BUCKETS = {
    "lcp": (0.5, 1.0, 1.5, 2.5, 4.0, 8.0),
    "fcp": (0.25, 0.5, 1.0, 1.8, 3.0, 6.0),
    "ttfb": (0.05, 0.1, 0.2, 0.5, 0.8, 1.8),
    "inp": (0.05, 0.1, 0.2, 0.5, 1.0),
    "cls": (0.01, 0.05, 0.1, 0.25, 0.5),
}
# Only these paths become a label value, so the label cannot be abused to grow the series count.
VITAL_PAGES = {
    "/": "dashboard",
    "/sleeves": "sleeves",
    "/accounts": "accounts",
    "/settings": "settings",
    "/import": "import",
    "/instruments": "instruments",
}

# Buckets tuned for a local app: most requests should land well under 250 ms.
LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


class Metrics:
    def __init__(self, version: str) -> None:
        self.registry = CollectorRegistry()
        ProcessCollector(registry=self.registry)
        PlatformCollector(registry=self.registry)
        GCCollector(registry=self.registry)

        self.requests = Counter(
            "http_requests_total",
            "HTTP requests by method, route template and status",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.duration = Histogram(
            "http_request_duration_seconds",
            "HTTP request duration by method and route template",
            ["method", "route"],
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.in_progress = Gauge(
            "http_requests_in_progress",
            "HTTP requests currently being handled",
            registry=self.registry,
        )
        build_info = Gauge(
            "myportfolio_build_info",
            "Build information (value is always 1)",
            ["version"],
            registry=self.registry,
        )
        build_info.labels(version=version).set(1)
        self.refresh_runs = Counter(
            "myportfolio_price_refresh_runs_total",
            "Price refresh runs by kind (full, quotes, manual) and outcome (ok, error)",
            ["kind", "outcome"],
            registry=self.registry,
        )
        self.vitals = {
            name: Histogram(
                f"myportfolio_web_vital_{name}",
                f"Browser {name.upper()} per page",
                ["page"],
                buckets=buckets,
                registry=self.registry,
            )
            for name, buckets in VITAL_BUCKETS.items()
        }
        self._domain: Callable[[], list[GaugeMetricFamily]] | None = None

    def observe_vital(self, name: str, path: str, value: float) -> bool:
        """Record one browser sample; ``False`` for an unknown metric or an implausible value."""
        histogram = self.vitals.get(name)
        if histogram is None or not 0 <= value <= 600:
            return False
        histogram.labels(page=VITAL_PAGES.get(path, "other")).observe(value)
        return True

    def set_domain_source(self, source: Callable[[], list[GaugeMetricFamily]]) -> None:
        """Gauges computed at scrape time from the app's own state (counts, states, timestamps)."""
        self._domain = source

    def render(self) -> bytes:
        body = generate_latest(self.registry)
        if self._domain is None:
            return body
        try:
            families = self._domain()
            up = 1.0
        except Exception:  # a broken database must not take /metrics down with it
            families, up = [], 0.0
        status = GaugeMetricFamily(
            "myportfolio_domain_metrics_up", "1 when the app could read its own state", value=up
        )
        return body + b"".join(_expose(f) for f in [status, *families])


def _expose(family: GaugeMetricFamily) -> bytes:
    lines = [f"# HELP {family.name} {family.documentation}", f"# TYPE {family.name} gauge"]
    for sample in family.samples:
        labels = ",".join(f'{k}="{v}"' for k, v in sorted(sample.labels.items()))
        lines.append(
            f"{sample.name}{{{labels}}} {sample.value}"
            if labels
            else f"{sample.name} {sample.value}"
        )
    return ("\n".join(lines) + "\n").encode()

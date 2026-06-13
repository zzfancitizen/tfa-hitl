from __future__ import annotations

from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

TEST_SYSTEM_ROLE = "TEST_SYSTEM_ROLE"


def new_reader_provider() -> tuple[InMemoryMetricReader, MeterProvider]:
    from opentelemetry.metrics import _internal as _metrics_internal

    _metrics_internal._METER_PROVIDER_SET_ONCE._done = False  # type: ignore[attr-defined]
    _metrics_internal._METER_PROVIDER = None  # type: ignore[attr-defined]
    reader = InMemoryMetricReader(preferred_temporality={})
    provider = MeterProvider(metric_readers=[reader])
    return reader, provider


def data_points_for(reader: InMemoryMetricReader, name: str) -> list[object]:
    metrics_data = reader.get_metrics_data()
    points: list[object] = []
    if metrics_data is None:
        return points
    for resource_metrics in metrics_data.resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                if metric.name == name:
                    for point in metric.data.data_points:
                        points.append(point)
    return points


def attrs_of(point: object) -> dict[str, object]:
    return dict(getattr(point, "attributes", {}) or {})


def value_of(point: object) -> int:
    return int(getattr(point, "value", 0))


def patch_metering_env() -> dict[str, str]:
    return {
        "APPFND_CLD_SYSTEM_ROLE": TEST_SYSTEM_ROLE,
        "SAP_METERING_ENTITY_ID": "AI-LPR999-STEP-0101-26Q1",
    }


class StubClaims:
    def __init__(self, sap_gtid: str | None = "tenant-abc") -> None:
        self.sap_gtid = sap_gtid

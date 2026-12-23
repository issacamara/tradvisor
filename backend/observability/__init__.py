"""Bounded, sanitized operational telemetry."""

from .events import OPERATIONAL_EVENT, OPERATIONAL_LOGGER, configure_json_stdout
from .health import is_stale

__all__ = ["OPERATIONAL_EVENT", "OPERATIONAL_LOGGER", "configure_json_stdout", "is_stale"]

"""Shared module loaders and row builders for the share observation tests."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[3] / "functions" / "shares"
LEGACY_SCRIPTS = Path(__file__).resolve().parents[3] / "functions" / "ingestion"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(LEGACY_SCRIPTS))


def _load_script(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


scraper = _load_script("share_scraper_for_tests", "scrape_shares.py")
loader = _load_script("share_loader_for_tests", "insert_shares.py")
actual_helper = importlib.util.spec_from_file_location(
    "share_helper_for_signature_tests", LEGACY_SCRIPTS / "helper.py"
)
assert actual_helper is not None and actual_helper.loader is not None
helper_module = importlib.util.module_from_spec(actual_helper)
sys.modules[actual_helper.name] = helper_module
actual_helper.loader.exec_module(helper_module)
actual_helper = helper_module


def _row(**updates):
    row = {
        "symbol": "ABC",
        "open": "1 000,25",
        "high": "1 100,50",
        "low": "900,00",
        "volume": "12",
        "close": "1 050,75",
        "session_date": "2026-09-21",
        "session_date_status": "verified",
        "trade_status": "traded",
        "collected_at": "2026-09-22T08:00:00Z",
        "known_at": "2026-09-22T08:00:00Z",
        "observation_id": "observation-1",
        "source_id": "richbourse-shares",
        "source_revision_id": "source-revision-1",
        "parser_version": "shares-parser-v1",
        "basis": "actual",
        "original_source_date": "2026-09-21",
        "price_basis_ref": "raw-v1",
        "suspension_status": "unknown",
    }
    row.update(updates)
    return row

from __future__ import annotations

import hashlib
import inspect
import sys
from datetime import datetime, timezone
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

from share_support import SCRIPTS, _load_script, _row, actual_helper, loader


def test_cloud_load_uses_actual_helper_signature_and_canonical_market_keys(monkeypatch) -> None:
    signature = inspect.signature(actual_helper.upsert_shares_and_archive)
    signature.bind(
        pd.DataFrame(),
        "project",
        "stocks",
        lambda: None,
        run_id="shares-run",
    )

    calls = []
    helper = ModuleType("helper")
    helper.get_project_number = lambda _project: "123"
    helper.move_csv_file_gcp = lambda *args: calls.append(("gcs-archive", *args))

    def upsert(
        frame,
        project_id,
        dataset,
        archive,
        *,
        run_id,
    ):
        calls.append(
            (
                "upsert",
                len(frame),
                project_id,
                dataset,
                run_id,
                frame.to_dict("records"),
            )
        )
        archive()

    helper.upsert_shares_and_archive = upsert
    monkeypatch.setitem(sys.modules, "helper", helper)
    google = ModuleType("google")
    google_auth = ModuleType("google.auth")
    google_auth.default = lambda: ("credentials", "project")
    google.auth = google_auth
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.auth", google_auth)
    monkeypatch.setenv("K_SERVICE", "share-loader")
    monkeypatch.setenv("FUNCTION_TARGET", "entry_point")

    evidence = loader._load_then_archive(
        SimpleNamespace(name="shares-2026-09-21.csv"),
        pd.DataFrame([_row()]),
    )

    assert evidence["loadable"] == 1
    assert calls == [
        (
            "upsert",
            1,
            "project",
            "stocks",
            "shares-" + hashlib.sha256(b"shares-2026-09-21.csv").hexdigest(),
            [
                {
                    "symbol": "ABC",
                    "name": "",
                    "open": 1000.25,
                    "high": 1100.5,
                    "low": 900.0,
                    "close": 1050.75,
                    "volume": 12.0,
                    "date": datetime(2026, 9, 21).date(),
                }
            ],
        ),
        ("gcs-archive", "data-123", "archive-123", "shares-2026-09-21.csv"),
    ]


def test_share_completion_follows_the_managed_write_and_is_sanitized(monkeypatch) -> None:
    helper = ModuleType("helper")
    helper.get_project_number = lambda _project: "123"
    helper.move_csv_file_gcp = lambda *_args: None
    helper.upsert_shares_and_archive = lambda *_args, **_kwargs: "a" * 64
    monkeypatch.setitem(sys.modules, "helper", helper)
    google = ModuleType("google")
    google_auth = ModuleType("google.auth")
    google_auth.default = lambda: ("credentials", "project")
    google.auth = google_auth
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.auth", google_auth)

    revisions: list[str] = []
    loader._load_then_archive(
        SimpleNamespace(name="shares.csv"), pd.DataFrame([_row()]), completion_revisions=revisions
    )
    completion = loader.managed_import_completion(
        "shares", revisions, completed_at=datetime(2026, 10, 18, tzinfo=timezone.utc)
    )

    assert completion == {
        "source": "shares",
        "status": "succeeded",
        "managed_write": {
            "revision_fingerprint": hashlib.sha256(b'["' + b"a" * 64 + b'"]').hexdigest(),
            "completed_at": "2026-10-18T00:00:00Z",
        },
    }
    replay = loader.managed_import_completion(
        "shares", list(reversed(revisions)), completed_at=datetime(2026, 10, 18, tzinfo=timezone.utc)
    )
    assert replay["managed_write"]["revision_fingerprint"] == completion["managed_write"]["revision_fingerprint"]


def test_share_archive_failure_never_records_a_completion_revision(monkeypatch) -> None:
    helper = ModuleType("helper")
    helper.get_project_number = lambda _project: "123"

    def upsert(_frame, _project, _dataset, archive, *, run_id):
        archive()
        return "a" * 64

    helper.upsert_shares_and_archive = upsert
    helper.move_csv_file_gcp = lambda *_args: (_ for _ in ()).throw(OSError("archive failed"))
    monkeypatch.setitem(sys.modules, "helper", helper)
    google = ModuleType("google")
    google_auth = ModuleType("google.auth")
    google_auth.default = lambda: ("credentials", "project")
    google.auth = google_auth
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.auth", google_auth)

    revisions: list[str] = []
    with pytest.raises(OSError, match="archive failed"):
        loader._load_then_archive(
            SimpleNamespace(name="shares.csv"), pd.DataFrame([_row()]), completion_revisions=revisions
        )

    assert revisions == []


def test_cloud_load_withholds_incomplete_target_row_but_archives(monkeypatch) -> None:
    calls = []
    helper = ModuleType("helper")
    helper.get_project_number = lambda _project: "123"
    helper.upsert_shares_and_archive = lambda *_args, **_kwargs: calls.append("upsert")
    helper.move_csv_file_gcp = lambda *args: calls.append(("archive", *args))
    monkeypatch.setitem(sys.modules, "helper", helper)
    google = ModuleType("google")
    google_auth = ModuleType("google.auth")
    google_auth.default = lambda: ("credentials", "project")
    google.auth = google_auth
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.auth", google_auth)
    monkeypatch.setenv("K_SERVICE", "share-loader")
    monkeypatch.setenv("FUNCTION_TARGET", "entry_point")

    evidence = loader._load_then_archive(
        SimpleNamespace(name="shares-incomplete.csv"), pd.DataFrame([_row(original_source_date="")])
    )

    assert evidence["loadable"] == 0
    assert evidence["missing_contract_evidence"] == 1
    assert calls == [("archive", "data-123", "archive-123", "shares-incomplete.csv")]


def test_retry_after_archive_failure_does_not_duplicate_canonical_observations(monkeypatch) -> None:
    canonical = {}
    archive_attempts = 0
    helper = ModuleType("helper")
    helper.get_project_number = lambda _project: "123"

    def upsert(frame, *_args):
        for row in frame.to_dict("records"):
            canonical[(row["symbol"], row["date"])] = row

    def archive(*_args):
        nonlocal archive_attempts
        archive_attempts += 1
        if archive_attempts == 1:
            raise OSError("archive move failed after data commit")


    helper.move_csv_file_gcp = archive

    def staged_upsert(frame, _project, _dataset, archive_callback, *, run_id):
        upsert(frame)
        archive_callback()

    helper.upsert_shares_and_archive = staged_upsert
    monkeypatch.setitem(sys.modules, "helper", helper)
    google = ModuleType("google")
    google_auth = ModuleType("google.auth")
    google_auth.default = lambda: ("credentials", "project")
    google.auth = google_auth
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.auth", google_auth)
    monkeypatch.setenv("K_SERVICE", "share-loader")
    monkeypatch.setenv("FUNCTION_TARGET", "entry_point")

    with pytest.raises(OSError, match="archive move failed"):
        loader._load_then_archive(SimpleNamespace(name="retry.csv"), pd.DataFrame([_row()]))
    retry = loader._load_then_archive(SimpleNamespace(name="retry.csv"), pd.DataFrame([_row()]))

    assert retry["loadable"] == 1
    assert retry["duplicate_or_revision_unknown"] == 0
    assert len(canonical) == 1
    assert archive_attempts == 2


def test_bigquery_failure_leaves_gcs_object_retryable(monkeypatch) -> None:
    calls = []
    helper = ModuleType("helper")
    helper.get_project_number = lambda _project: "123"

    def upsert(*_args):
        calls.append("upsert")
        if len(calls) == 1:
            raise RuntimeError("BigQuery unavailable")

    def staged_upsert(_frame, _project, _dataset, archive_callback, *, run_id):
        upsert()
        archive_callback()

    helper.upsert_shares_and_archive = staged_upsert
    helper.move_csv_file_gcp = lambda *_args: calls.append("archive")
    monkeypatch.setitem(sys.modules, "helper", helper)
    google = ModuleType("google")
    google_auth = ModuleType("google.auth")
    google_auth.default = lambda: ("credentials", "project")
    google.auth = google_auth
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.auth", google_auth)
    monkeypatch.setenv("K_SERVICE", "share-loader")
    monkeypatch.setenv("FUNCTION_TARGET", "entry_point")

    with pytest.raises(RuntimeError, match="BigQuery unavailable"):
        loader._load_then_archive(SimpleNamespace(name="retry.csv"), pd.DataFrame([_row()]))
    loader._load_then_archive(SimpleNamespace(name="retry.csv"), pd.DataFrame([_row()]))

    assert calls == ["upsert", "upsert", "archive"]


def test_share_entrypoints_do_not_require_cloud_function_marker_variables() -> None:
    for module_path in (SCRIPTS / "scrape_shares.py", SCRIPTS / "insert_shares.py"):
        source = module_path.read_text()
        assert "K_SERVICE" not in source
        assert "FUNCTION_TARGET" not in source


def test_importing_share_modules_has_no_storage_side_effects(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.delenv("FUNCTION_TARGET", raising=False)

    _load_script("side_effect_free_scraper", "scrape_shares.py")
    _load_script("side_effect_free_loader", "insert_shares.py")

    assert not list(tmp_path.iterdir())

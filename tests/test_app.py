"""Remote page and dashboard smoke tests. Skipped when the optional extras aren't installed."""

import os

import pytest

from signal_pipeline.config import load_settings
from signal_pipeline.odds.demo import DemoOddsSource


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    monkeypatch.setenv("PIPELINE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PIPELINE_STRATEGIES_DIR", str(tmp_path / "none"))
    monkeypatch.delenv("TELEGRAM_TOKEN", raising=False)
    from signal_pipeline.service import Pipeline

    p = Pipeline(load_settings(env_file=tmp_path / "missing.env"), source=DemoOddsSource())
    yield p
    p.close()


def test_remote_requires_token(pipeline):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from signal_pipeline.remote.server import create_app

    client = TestClient(create_app(pipeline, "s3cret"))
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/status?token=wrong").status_code == 401
    ok = client.get("/api/status", headers={"Authorization": "Bearer s3cret"})
    assert ok.status_code == 200 and {c["name"] for c in ok.json()["health"]} >= {"results", "odds"}
    assert "Újraindítás" in client.get("/?token=s3cret").text


def test_pipeline_cycle_with_demo_source(pipeline):
    report = pipeline.cycle()
    assert report.offers > 0 and report.new_signals == []  # no strategies loaded


def test_dashboard_builds(pipeline):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from signal_pipeline.ui.app import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow(pipeline)
    window._refresh_status()
    for i in range(len(window.views)):
        window.sidebar._on_nav(i)
        app.processEvents()
    assert window.windowTitle() == "Signal pipeline"
    window.timer.stop()
    window.deleteLater()
    app.processEvents()


def test_turnus_status_view_switches_blocks_and_lists_players(pipeline):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from conftest import match
    from PySide6.QtWidgets import QApplication

    from signal_pipeline.store import upsert_matches
    from signal_pipeline.ui.compat import runtime
    from signal_pipeline.ui.turnus_status_view import TurnusStatusView

    app = QApplication.instance() or QApplication([])
    runtime.PIPELINE = pipeline
    row = match(1, "Ann", "Bob", 2, 1)
    row.update(venue="Wembley", turnus=8)
    upsert_matches(pipeline.conn, [row])
    view = TurnusStatusView()
    key = ("Wembley", 8)
    total = len(view._rows)
    assert view._rows[key].btn.text() == "ON" and view.count_lbl.text().endswith(f"{total} / {total}")
    view._toggle(key)
    assert view._rows[key].btn.text() == "OFF" and not pipeline.block_filter.is_on(*key)
    assert view.count_lbl.text().endswith(f"{total - 1} / {total}")
    view._select(key)
    assert "2 játékos" in view.players_title.text()
    view._set_league("12min")
    assert ("Etihad", 7) in view._rows and key not in view._rows
    view.deleteLater()
    app.processEvents()


def test_h2h_compat_reads_the_database(pipeline):
    from conftest import match

    from signal_pipeline.store import upsert_matches
    from signal_pipeline.ui.compat import runtime
    from signal_pipeline.ui.compat.h2h_names import load_index
    from signal_pipeline.ui.compat.h2h_reader import get_h2h_teams, get_player_h2h_stats

    runtime.PIPELINE = pipeline
    upsert_matches(pipeline.conn, [match(1, "Ann", "Bob", 3, 1), match(2, "Bob", "Ann", 2, 2),
                                   match(3, "Ann", "Cid", 1, 0, fmt="12min")])
    stats = get_player_h2h_stats("ann", "BOB")
    assert stats["overall"]["n"] == 2 and stats["overall"]["w1"] == 1 and stats["overall"]["d"] == 1
    assert stats["recent"][0]["g1"] == 2   # newest first, from Ann's side
    assert get_h2h_teams("Ann", "Bob") == (["A", "B"], ["A", "B"])
    names, opponents = load_index("8")
    assert names == ["Ann", "Bob"] and opponents["Ann"] == ["Bob"]

import json
import os

from conftest import match

from signal_pipeline.block_filter import BlockFilter
from signal_pipeline.schedule import block_players
from signal_pipeline.store import upsert_matches


def test_only_switched_off_blocks_are_stored(tmp_path):
    path = tmp_path / "data" / "block_filter.json"
    bf = BlockFilter(path)
    assert bf.is_on("Wembley", 8) and not path.exists()  # no file: everything is on
    bf.set_on("Wembley", 8, False)
    bf.set_on("Wembley", 9, False)
    bf.set_on("Etihad", 7, False)
    bf.set_on("Wembley", 9, True)
    assert json.loads(path.read_text("utf-8")) == {"Etihad": [7], "Wembley": [8]}
    assert not bf.is_on("Wembley", 8) and bf.is_on("Wembley", 9) and bf.is_on("Old Trafford", 8)
    assert bf.off_blocks() == {("Wembley", 8), ("Etihad", 7)}
    bf.set_on("Wembley", 8, True)
    bf.set_on("Etihad", 7, True)
    assert json.loads(path.read_text("utf-8")) == {} and bf.off_blocks() == set()


def test_change_is_seen_without_restart(tmp_path):
    path = tmp_path / "block_filter.json"
    view, engine = BlockFilter(path), BlockFilter(path)  # e.g. the dashboard and a headless run
    assert engine.is_on("Wembley", 8)
    view.set_on("Wembley", 8, False)
    assert not engine.is_on("Wembley", 8)


def test_damaged_file_keeps_the_last_good_state(tmp_path):
    path = tmp_path / "block_filter.json"
    bf = BlockFilter(path)
    bf.set_on("Wembley", 8, False)
    assert not bf.is_on("Wembley", 8)
    path.write_text("{ half", encoding="utf-8")
    later = os.path.getmtime(path) + 10  # make sure the change is noticed
    os.utime(path, (later, later))
    assert not bf.is_on("Wembley", 8) and bf.is_on("Wembley", 9)


def test_block_players_counts_days_and_matches(conn):
    def m(i, p1, p2, day, venue="Wembley", turnus=8, fmt="8min"):
        row = match(i, p1, p2, 1, 0, fmt=fmt)
        row.update(battle_day=day, venue=venue, turnus=turnus)
        return row

    upsert_matches(
        conn,
        [
            m(1, "Ann", "Bob", "2026-01-01"),
            m(2, "Bob", "Ann", "2026-01-01"),
            m(3, "ann", "Cid", "2026-01-05"),  # the same player, written differently
            m(4, "Ann", "Dan", "2026-01-05", turnus=9),
            m(5, "Ann", "Eve", "2026-01-05", venue="Old Trafford"),
            m(6, "Ann", "Fay", "2026-01-05", fmt="12min"),
        ],
    )
    players = block_players(conn, "8min", "Wembley", 8)
    assert [(name.lower(), days, matches, last) for name, days, matches, last in players] == [
        ("ann", 2, 3, "2026-01-05"),
        ("bob", 1, 2, "2026-01-01"),
        ("cid", 1, 1, "2026-01-05"),
    ]
    recent = block_players(conn, "8min", "Wembley", 8, since="2026-01-02")
    assert [(name.lower(), days, matches) for name, days, matches, _ in recent] == [("ann", 1, 1), ("cid", 1, 1)]
    assert block_players(conn, "12min", "Wembley", 8)[0][1:3] == (1, 1)
    assert block_players(conn, "8min", "Anfield", 1) == []

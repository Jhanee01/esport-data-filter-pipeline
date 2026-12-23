from conftest import match

from signal_pipeline.schedule import Schedule, _day_minutes, block_status, fill_missing_turnus
from signal_pipeline.store import upsert_matches

DAY = "2026-11-03"


def test_classify_by_block_start():
    s = Schedule.bundled()
    assert s.classify("Stamford Bridge", DAY, "06:30") == (1, "day")
    assert s.classify("Wembley", DAY, "22:12") == (8, "night")  # within tolerance
    assert s.classify("Anfield", DAY, "17:50") == (5, "afternoon")
    assert s.classify("Nowhere", DAY, "10:00") == (None, None)


def test_blocks_cover_both_formats_and_cross_midnight():
    blocks = Schedule.bundled().blocks(DAY)
    assert {b.format for b in blocks} == {"8min", "12min"}
    t10 = next(b for b in blocks if b.venue == "Stamford Bridge" and b.turnus == 10)
    assert t10.start == "02:00" and t10.start_min > _day_minutes("23:50")  # after midnight sorts last


def test_block_status(conn):
    row = match(1, "Ann", "Bob", 2, 1)
    row.update(battle_day=DAY, venue="Stamford Bridge", local_time="06:40")
    upsert_matches(conn, [row])
    st = block_status(conn, DAY, now_min=_day_minutes("12:00"))
    assert st[("Stamford Bridge", 1)] == "done"
    assert st[("Old Trafford", 1)] == "overdue"
    assert st[("Stamford Bridge", 5)] == "pending"
    assert block_status(conn, DAY, now_min=_day_minutes("06:50"))[("Stamford Bridge", 1)] == "running"


def test_latest_league_starts_earlier_from_december_8():
    s = Schedule.bundled()
    assert s.classify("San Siro", "2026-12-07", "11:20") == (3, "day")
    assert s.classify("San Siro", "2026-12-08", "10:20") == (3, "day")
    assert s.classify("San Siro", "2026-12-08", "20:20") == (8, "afternoon")
    assert s.classify("San Siro", "2026-12-08", "21:20") == (None, None)  # the old turnus 8 slot


def test_fill_missing_turnus(conn):
    def m(i, tournament, venue, start_utc, turnus=None, session=None):
        row = match(i, "Ann", "Bob", 1, 0)
        row.update(tournament_id=tournament, venue=venue, battle_day="2026-12-10", start_utc=start_utc,
                   turnus=turnus, session=session)
        return row

    upsert_matches(
        conn,
        [
            m(1, 10, "San Siro", "2026-12-10T09:20:00+00:00"),  # 10:20 local: turnus 3 since 12-08
            m(2, 10, "San Siro", "2026-12-10T09:32:00+00:00"),
            m(3, 11, "San Siro", "2026-12-10T10:20:00+00:00"),  # 11:20 local: no such slot any more
            m(4, 12, "Wembley", "2026-12-10T09:20:00+00:00", turnus=5, session="afternoon"),  # kept as is
        ],
    )
    assert fill_missing_turnus(conn) == 2
    rows = {r["id"]: (r["turnus"], r["session"]) for r in conn.execute("SELECT * FROM matches")}
    assert rows == {1: (3, "day"), 2: (3, "day"), 3: (None, None), 4: (5, "afternoon")}
    assert fill_missing_turnus(conn) == 0

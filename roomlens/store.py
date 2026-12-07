"""SQLite 存储层：建表、写入、查询。"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from .config import DB_PATH
from .models import Building, Campus, Classroom, Occupancy, RoomSlot

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS campus (
    id   TEXT PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS building (
    id        TEXT PRIMARY KEY,
    campus_id TEXT NOT NULL,
    name      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS classroom (
    id        TEXT PRIMARY KEY,
    building_id TEXT NOT NULL,
    campus_id   TEXT NOT NULL,
    name        TEXT NOT NULL,
    room_no     TEXT DEFAULT '',
    capacity    INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_classroom_building ON classroom(building_id);

CREATE TABLE IF NOT EXISTS occupancy (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    classroom_id TEXT NOT NULL,
    term        TEXT NOT NULL,
    week        INTEGER NOT NULL,
    weekday     INTEGER NOT NULL,
    period_start INTEGER NOT NULL,
    period_end   INTEGER NOT NULL,
    course      TEXT DEFAULT '',
    teacher     TEXT DEFAULT '',
    class_name  TEXT DEFAULT '',
    raw         TEXT DEFAULT '',
    fetched_at  TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_occ_lookup
    ON occupancy(term, week, weekday, classroom_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_occ
    ON occupancy(classroom_id, term, week, weekday, period_start, period_end, course);

CREATE TABLE IF NOT EXISTS crawl_run (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  TEXT,
    finished_at TEXT,
    term        TEXT,
    weeks       TEXT,
    classrooms  INTEGER DEFAULT 0,
    occupancy   INTEGER DEFAULT 0,
    status      TEXT,
    note        TEXT
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str = DB_PATH) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---------- 基础写入 ----------

    def close(self) -> None:
        self.conn.close()

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.conn.commit()

    def get_meta(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def upsert_campus(self, campuses: Iterable[Campus]) -> None:
        self.conn.executemany(
            "INSERT INTO campus(id, name) VALUES(?, ?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name",
            [(c.id, c.name) for c in campuses],
        )
        self.conn.commit()

    def upsert_building(self, buildings: Iterable[Building]) -> None:
        self.conn.executemany(
            "INSERT INTO building(id, campus_id, name) VALUES(?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET campus_id=excluded.campus_id, name=excluded.name",
            [(b.id, b.campus_id, b.name) for b in buildings],
        )
        self.conn.commit()

    def upsert_classroom(self, rooms: Iterable[Classroom]) -> None:
        self.conn.executemany(
            "INSERT INTO classroom(id, building_id, campus_id, name, room_no, capacity) "
            "VALUES(?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET building_id=excluded.building_id, "
            "campus_id=excluded.campus_id, name=excluded.name, "
            "room_no=excluded.room_no, capacity=excluded.capacity",
            [(r.id, r.building_id, r.campus_id, r.name, r.room_no, r.capacity) for r in rooms],
        )
        self.conn.commit()

    def add_occupancy(self, items: Iterable[Occupancy]) -> int:
        rows = [
            (
                o.classroom_id, o.term, o.week, o.weekday,
                o.period_start, o.period_end, o.course, o.teacher,
                o.class_name, o.raw, _now(),
            )
            for o in items
        ]
        if not rows:
            return 0
        before = self.conn.total_changes
        self.conn.executemany(
            "INSERT INTO occupancy(classroom_id, term, week, weekday, period_start, "
            "period_end, course, teacher, class_name, raw, fetched_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT DO NOTHING",
            rows,
        )
        self.conn.commit()
        return self.conn.total_changes - before

    def clear_occupancy(self, term: str, weeks: Sequence[int] | None = None) -> int:
        cur = self.conn.execute("DELETE FROM occupancy WHERE term=?", (term,))
        if weeks:
            marks = ",".join("?" * len(weeks))
            cur = self.conn.execute(
                f"DELETE FROM occupancy WHERE term=? AND week IN ({marks})",
                (term, *weeks),
            )
        self.conn.commit()
        return cur.rowcount

    def start_run(self, term: str, weeks: Sequence[int]) -> int:
        cur = self.conn.execute(
            "INSERT INTO crawl_run(started_at, term, weeks, status) VALUES(?, ?, ?, ?)",
            (_now(), term, ",".join(map(str, weeks)), "running"),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def finish_run(self, run_id: int, classrooms: int, occupancy: int, status: str, note: str = "") -> None:
        self.conn.execute(
            "UPDATE crawl_run SET finished_at=?, classrooms=?, occupancy=?, status=?, note=? "
            "WHERE id=?",
            (_now(), classrooms, occupancy, status, note, run_id),
        )
        self.conn.commit()

    # ---------- 查询 ----------

    def campuses(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT cp.id, cp.name, COUNT(c.id) AS rooms "
            "FROM campus cp LEFT JOIN classroom c ON c.campus_id = cp.id "
            "GROUP BY cp.id, cp.name ORDER BY cp.id"
        ).fetchall()
        return [dict(r) for r in rows]

    def buildings(self, campus_id: str = "") -> list[dict]:
        sql = (
            "SELECT b.id, b.name, b.campus_id, cp.name AS campus_name, COUNT(c.id) AS rooms "
            "FROM building b "
            "LEFT JOIN campus cp ON cp.id = b.campus_id "
            "LEFT JOIN classroom c ON c.building_id = b.id "
        )
        args: tuple = ()
        if campus_id:
            sql += "WHERE b.campus_id = ? "
            args = (campus_id,)
        sql += "GROUP BY b.id ORDER BY b.campus_id, b.name"
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def terms(self) -> list[str]:
        rows = self.conn.execute(
            "SELECT DISTINCT term FROM occupancy ORDER BY term DESC"
        ).fetchall()
        return [r["term"] for r in rows]

    def weeks(self, term: str) -> list[int]:
        rows = self.conn.execute(
            "SELECT DISTINCT week FROM occupancy WHERE term=? ORDER BY week", (term,)
        ).fetchall()
        return [r["week"] for r in rows]

    def free_rooms(
        self,
        term: str,
        week: int,
        weekday: int,
        periods: Sequence[int],
        campus_id: str = "",
        building_id: str = "",
        min_capacity: int = 0,
        keyword: str = "",
        limit: int = 500,
    ) -> list[dict]:
        """给定周次 / 星期 / 节次集合，返回完全空闲的教室。"""
        periods = [p for p in periods if 1 <= p <= 12] or list(range(1, 13))
        sql = [
            "SELECT c.id, c.name AS classroom_name, c.capacity, c.room_no,",
            "       b.name AS building_name, b.id AS building_id,",
            "       cp.name AS campus_name, cp.id AS campus_id",
            "FROM classroom c",
            "JOIN building b ON b.id = c.building_id",
            "JOIN campus cp ON cp.id = c.campus_id",
            "WHERE 1=1",
        ]
        args: list = []
        if campus_id:
            sql.append("AND c.campus_id = ?")
            args.append(campus_id)
        if building_id:
            sql.append("AND c.building_id = ?")
            args.append(building_id)
        if min_capacity:
            sql.append("AND c.capacity >= ?")
            args.append(min_capacity)
        if keyword:
            sql.append("AND (c.name LIKE ? OR b.name LIKE ?)")
            args.extend([f"%{keyword}%", f"%{keyword}%"])

        for p in periods:
            sql.append(
                "AND NOT EXISTS (SELECT 1 FROM occupancy o WHERE o.classroom_id = c.id "
                "AND o.term = ? AND o.week = ? AND o.weekday = ? "
                "AND o.period_start <= ? AND o.period_end >= ?)"
            )
            args.extend([term, week, weekday, p, p])

        sql.append("ORDER BY cp.id, b.name, c.name LIMIT ?")
        args.append(limit)
        rows = self.conn.execute(" ".join(sql), args).fetchall()
        return [dict(r) for r in rows]

    def busy_rooms(
        self, term: str, week: int, weekday: int, period: int,
        campus_id: str = "", building_id: str = "", limit: int = 500,
    ) -> list[dict]:
        sql = (
            "SELECT c.id, c.name AS classroom_name, b.name AS building_name,"
            "       cp.name AS campus_name, o.course, o.teacher, o.class_name,"
            "       o.period_start, o.period_end"
            " FROM occupancy o"
            " JOIN classroom c ON c.id = o.classroom_id"
            " JOIN building b ON b.id = c.building_id"
            " JOIN campus cp ON cp.id = c.campus_id"
            " WHERE o.term=? AND o.week=? AND o.weekday=?"
            "   AND o.period_start <= ? AND o.period_end >= ?"
        )
        args: list = [term, week, weekday, period, period]
        if campus_id:
            sql += " AND c.campus_id = ?"
            args.append(campus_id)
        if building_id:
            sql += " AND c.building_id = ?"
            args.append(building_id)
        sql += " ORDER BY cp.id, b.name, c.name LIMIT ?"
        args.append(limit)
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def room_week(self, term: str, week: int, classroom_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT weekday, period_start, period_end, course, teacher, class_name, raw "
            "FROM occupancy WHERE term=? AND week=? AND classroom_id=? "
            "ORDER BY weekday, period_start",
            (term, week, classroom_id),
        ).fetchall()
        return [dict(r) for r in rows]

    def grid(
        self, term: str, week: int, campus_id: str = "", building_id: str = "",
        limit_rooms: int = 300,
    ) -> dict:
        """整张占用网格：每间教室 × 7 天 × 12 节，1=占用。"""
        rooms = self.free_rooms(
            term=term, week=week, weekday=1, periods=list(range(1, 13)),
            campus_id=campus_id, building_id=building_id, limit=limit_rooms,
        )
        # free_rooms 已经按"全天空闲"过滤，这里要拿全部教室
        sql = [
            "SELECT c.id, c.name AS classroom_name, c.capacity,",
            "       b.name AS building_name, cp.name AS campus_name",
            "FROM classroom c JOIN building b ON b.id=c.building_id",
            "JOIN campus cp ON cp.id=c.campus_id WHERE 1=1",
        ]
        args: list = []
        if campus_id:
            sql.append("AND c.campus_id=?")
            args.append(campus_id)
        if building_id:
            sql.append("AND c.building_id=?")
            args.append(building_id)
        sql.append("ORDER BY cp.id, b.name, c.name LIMIT ?")
        args.append(limit_rooms)
        rooms = [dict(r) for r in self.conn.execute(" ".join(sql), args).fetchall()]

        occ = self.conn.execute(
            "SELECT classroom_id, weekday, period_start, period_end, course, teacher "
            "FROM occupancy WHERE term=? AND week=?",
            (term, week),
        ).fetchall()

        cells: dict[str, dict[tuple[int, int], str]] = {}
        for o in occ:
            for p in range(o["period_start"], o["period_end"] + 1):
                cells.setdefault(o["classroom_id"], {})[(o["weekday"], p)] = (
                    o["course"] or o["teacher"] or "占用"
                )

        out = []
        for r in rooms:
            row = dict(r)
            row["slots"] = [
                {
                    "weekday": d,
                    "period": p,
                    "busy": bool(cells.get(r["id"], {}).get((d, p))),
                    "course": cells.get(r["id"], {}).get((d, p), ""),
                }
                for d in range(1, 8)
                for p in range(1, 13)
            ]
            out.append(row)
        return {"term": term, "week": week, "rooms": out}

    def stats(self) -> dict:
        def one(sql: str, args: tuple = ()) -> int:
            row = self.conn.execute(sql, args).fetchone()
            return int(row[0]) if row and row[0] is not None else 0

        return {
            "campuses": one("SELECT COUNT(*) FROM campus"),
            "buildings": one("SELECT COUNT(*) FROM building"),
            "classrooms": one("SELECT COUNT(*) FROM classroom"),
            "occupancy": one("SELECT COUNT(*) FROM occupancy"),
            "terms": self.terms(),
            "last_crawl": self.get_meta("last_crawl_at", ""),
            "last_term": self.get_meta("last_term", ""),
            "source": self.get_meta("source", ""),
        }

    def recent_runs(self, limit: int = 10) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM crawl_run ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

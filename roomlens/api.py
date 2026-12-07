"""FastAPI 查询接口 + 静态 WebUI。"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import load_settings
from .store import Store
from .termdate import describe

WEB_DIR = Path(__file__).resolve().parent / "web"

app = FastAPI(title="RoomLens", version="0.1.0", docs_url="/api/docs")
app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

_store: Store | None = None


def store() -> Store:
    global _store
    if _store is None:
        _store = Store()
    return _store


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/overview")
def overview() -> dict:
    s = store()
    st = s.stats()
    terms = st["terms"] or [st["last_term"] or "未知学期"]
    term = st["last_term"] if st["last_term"] in terms else terms[0]
    has_capacity = bool(
        s.conn.execute("SELECT 1 FROM classroom WHERE capacity > 0 LIMIT 1").fetchone()
    )
    today_info = describe(term, date.today(), load_settings().term_start)
    today_info["in_range"] = bool(
        today_info["week"] and today_info["week"] in (s.weeks(term) if term else [])
    )
    return {
        **st,
        "term": term,
        "terms": terms,
        "weeks": s.weeks(term) if term else [],
        "campuses": s.campuses(),
        "buildings": s.buildings(),
        "source": st["source"] or "empty",
        "has_capacity": has_capacity,
        "today": today_info,
    }


@app.get("/api/today")
def today(term: str = Query("")) -> dict:
    """今天落在第几周星期几 —— 「今天」按钮的数据来源。"""
    s = store()
    term = term or (s.stats()["last_term"] or "")
    info = describe(term, date.today(), load_settings().term_start)
    weeks = s.weeks(term) if term else []
    info["available_weeks"] = weeks
    info["in_range"] = bool(info["week"] and info["week"] in weeks)
    return info


@app.get("/api/free")
def free(
    term: str = Query(""),
    week: int = Query(1, ge=1, le=30),
    weekday: int = Query(1, ge=1, le=7),
    periods: str = Query("1,2", description="逗号分隔节次，如 1,2 或 1-4"),
    campus_id: str = Query(""),
    building_id: str = Query(""),
    min_capacity: int = Query(0, ge=0),
    keyword: str = Query(""),
    limit: int = Query(400, ge=1, le=2000),
) -> dict:
    s = store()
    term = term or (s.stats()["last_term"] or "")
    if not term:
        raise HTTPException(400, "还没有数据，先跑一次抓取或演示数据")
    plist = _parse_periods(periods)
    rows = s.free_rooms(
        term=term, week=week, weekday=weekday, periods=plist,
        campus_id=campus_id, building_id=building_id,
        min_capacity=min_capacity, keyword=keyword, limit=limit,
    )
    total_rooms = len(s.free_rooms(
        term=term, week=week, weekday=weekday, periods=list(range(1, 13)),
        campus_id=campus_id, building_id=building_id,
        min_capacity=min_capacity, keyword=keyword, limit=5000,
    ))
    return {
        "term": term, "week": week, "weekday": weekday,
        "periods": plist, "count": len(rows),
        "day_total": total_rooms, "rooms": rows,
    }


@app.get("/api/busy")
def busy(
    term: str = Query(""),
    week: int = Query(1, ge=1, le=30),
    weekday: int = Query(1, ge=1, le=7),
    period: int = Query(1, ge=1, le=12),
    campus_id: str = Query(""),
    building_id: str = Query(""),
) -> dict:
    s = store()
    term = term or (s.stats()["last_term"] or "")
    return {"rooms": s.busy_rooms(term, week, weekday, period, campus_id, building_id)}


@app.get("/api/grid")
def grid(
    term: str = Query(""),
    week: int = Query(1, ge=1, le=30),
    campus_id: str = Query(""),
    building_id: str = Query(""),
    limit_rooms: int = Query(200, ge=1, le=1000),
) -> dict:
    s = store()
    term = term or (s.stats()["last_term"] or "")
    if not term:
        raise HTTPException(400, "还没有数据")
    return s.grid(term, week, campus_id, building_id, limit_rooms)


@app.get("/api/room")
def room(
    classroom_id: str = Query(...),
    term: str = Query(""),
    week: int = Query(1, ge=1, le=30),
) -> dict:
    s = store()
    term = term or (s.stats()["last_term"] or "")
    rows = s.room_week(term, week, classroom_id)
    return {"classroom_id": classroom_id, "term": term, "week": week, "slots": rows}


@app.get("/api/runs")
def runs(limit: int = Query(10, ge=1, le=50)) -> dict:
    return {"runs": store().recent_runs(limit)}


@app.get("/api/health")
def health() -> dict:
    st = store().stats()
    return {
        "ok": True,
        "classrooms": st["classrooms"],
        "occupancy": st["occupancy"],
        "source": st["source"],
        "settings": {"host": load_settings().host, "port": load_settings().port},
    }


@app.exception_handler(500)
def boom(_request, exc):  # pragma: no cover
    return JSONResponse({"error": str(exc)}, status_code=500)


def _parse_periods(raw: str) -> list[int]:
    out: set[int] = set()
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, _, b = part.partition("-")
            try:
                lo, hi = int(a), int(b)
            except ValueError:
                continue
            out.update(range(min(lo, hi), max(lo, hi) + 1))
        elif part.isdigit():
            out.add(int(part))
    return sorted(p for p in out if 1 <= p <= 12) or [1, 2]

"""HTTP 接口测试（TestClient，临时库）。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from roomlens import api as api_mod
from roomlens.models import Building, Campus, Classroom, Occupancy
from roomlens.store import Store

TERM = "2025-2026-1"


@pytest.fixture()
def client(tmp_path):
    s = Store(tmp_path / "api.db")
    s.upsert_campus([Campus("01", "奉贤校区")])
    s.upsert_building([Building("F-A", "01", "A教")])
    s.upsert_classroom([
        Classroom(id="F-A::A101", building_id="F-A", campus_id="01", name="A101",
                  room_no="101", capacity=120),
        Classroom(id="F-A::A102", building_id="F-A", campus_id="01", name="A102",
                  room_no="102", capacity=60),
    ])
    s.add_occupancy([Occupancy("F-A::A101", TERM, 1, 1, 1, 2, "高数", "张三", "化工2301")])
    s.set_meta("last_term", TERM)
    s.set_meta("source", "ecust-jsxsd")

    api_mod._store = s
    with TestClient(api_mod.app) as c:
        yield c
    s.close()
    api_mod._store = None


def test_overview(client):
    r = client.get("/api/overview")
    assert r.status_code == 200
    data = r.json()
    assert data["term"] == TERM
    assert data["classrooms"] == 2
    assert data["weeks"] == [1]
    assert data["campuses"][0]["name"] == "奉贤校区"


def test_free_and_empty(client):
    r = client.get("/api/free", params={"week": 1, "weekday": 1, "periods": "1,2"})
    assert r.status_code == 200
    data = r.json()
    assert [x["classroom_name"] for x in data["rooms"]] == ["A102"]
    assert data["periods"] == [1, 2]

    r = client.get("/api/free", params={"week": 1, "weekday": 1, "periods": "3,4"})
    assert {x["classroom_name"] for x in r.json()["rooms"]} == {"A101", "A102"}


def test_free_period_range_syntax(client):
    r = client.get("/api/free", params={"week": 1, "weekday": 1, "periods": "1-4"})
    assert r.status_code == 200
    assert r.json()["periods"] == [1, 2, 3, 4]


def test_busy(client):
    r = client.get("/api/busy", params={"week": 1, "weekday": 1, "period": 2})
    rooms = r.json()["rooms"]
    assert len(rooms) == 1
    assert rooms[0]["course"] == "高数"


def test_grid_and_room(client):
    g = client.get("/api/grid", params={"week": 1}).json()
    assert len(g["rooms"]) == 2
    assert len(g["rooms"][0]["slots"]) == 7 * 12

    r = client.get("/api/room", params={"classroom_id": "F-A::A101", "week": 1}).json()
    assert len(r["slots"]) == 1
    assert r["slots"][0]["course"] == "高数"


def test_health_and_index(client):
    assert client.get("/api/health").json()["ok"] is True
    page = client.get("/")
    assert page.status_code == 200
    assert "RoomLens" in page.text


def test_invalid_week_rejected(client):
    assert client.get("/api/free", params={"week": 0}).status_code == 422

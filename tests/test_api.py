from fastapi.testclient import TestClient

from aerowatch import agent
from aerowatch.api import app

client = TestClient(app)


def test_meta_and_scenario():
    meta = client.get("/api/meta").json()
    assert {s["id"] for s in meta["scenarios"]} == {"patrol", "drill"}
    data = client.get("/api/patrol").json()
    ids = {f["id"] for f in data["frames"]}
    assert data["summary"] and all(a["frame_id"] in ids for a in data["alerts"])
    assert client.get(data["frames"][0]["image"]).status_code == 200
    assert client.get("/api/unknown").status_code == 422


def test_search():
    data = client.get("/api/patrol").json()
    by_id = {f["id"]: f for f in data["frames"]}
    hits = client.get("/api/patrol/search", params={"q": "bus", "start": "16:00"}).json()["frames"]
    assert hits and all("bus" in by_id[i]["counts"] and by_id[i]["clock"] >= "16:00" for i in hits)
    assert client.get("/api/patrol/search", params={"start": "99:00"}).status_code == 422


def test_replay_matches_index_and_honours_overrides():
    data = client.get("/api/drill").json()
    n = len(data["frames"])
    full = client.post("/api/drill/replay", json={"position": n}).json()
    assert len(full["alerts"]) == len(data["alerts"])
    off = client.post("/api/drill/replay", json={"position": n, "overrides": {"disabled": ["fire_or_smoke"]}}).json()
    assert "fire_or_smoke" not in {a["rule"] for a in off["alerts"]}


def test_custom_frame():
    frame = {"after": 0, "time": "23:30", "location": "academy entrance", "text": "one person", "hold": 2}
    r = client.post("/api/drill/replay", json={"position": 0, "injected": [frame]}).json()
    assert r["current"]["clock"] == "23:32"
    assert "loitering_at_night" in {a["rule"] for a in r["alerts"]}
    bad = {**frame, "location": "moon"}
    assert client.post("/api/drill/replay", json={"position": 0, "injected": [bad]}).status_code == 422


def test_ask(monkeypatch):
    monkeypatch.setattr(agent, "answer", lambda q, s, h: {"text": q, "tools": [], "frame_ids": [], "source": "local"})
    assert client.post("/api/drill/ask", json={"question": "hi"}).json()["text"] == "hi"
    assert client.post("/api/drill/ask", json={"question": ""}).status_code == 422


def test_video_supports_range_requests():
    v = client.get("/api/patrol").json()["videos"][0]
    r = client.get(v["src"], headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and r.headers["content-type"] == "video/mp4"

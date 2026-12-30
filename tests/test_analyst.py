import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aerowatch import agent, index, llm
from aerowatch.alerts import in_window, load_rules
from aerowatch.analyst import Analyst
from aerowatch.pipeline import analyse, load_patrol
from aerowatch.simulate import load_simulation, make_observation, parse_objects
from aerowatch.track import link

ZONES = load_patrol()["zones"]


def obs(time, location, text, day="2018-03-07", **kw):
    return make_observation(f"{day}T{time}", location, text, ZONES, **kw)


def run(*frames):
    return analyse(list(frames), ZONES)


def rules_fired(a):
    return [x["rule"] for x in a.alerts]


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "index.db"
    index.reset(path)
    a = run(obs("12:00:00", "bus station", "A blue truck parked by the shelter."),
            obs("12:05:00", "academy entrance", "A red car and two people."),
            obs("13:10:00", "access road", "A white van driving in."))
    index.save_scenario("patrol", a, {"summary": a.summary()}, path)
    return path


def test_truck_is_logged_with_context():
    a = run(obs("12:00:00", "bus station", "blue truck at the stop"))
    assert a.events[0]["message"] == "Blue truck spotted at bus station, 12:00."


def test_same_truck_in_consecutive_frames_is_one_visit():
    a = run(obs("12:00:00", "bus station", "blue truck"), obs("12:01:00", "bus station", "blue truck"))
    assert len(a.memory.visits("blue truck")) == 1
    assert len(a.events) == 1


def test_returning_truck_is_remembered_and_flagged():
    a = run(obs("12:00:00", "bus station", "blue Ford F150 truck"),
            obs("15:00:00", "bus station", "blue Ford F150 truck"))
    assert len(a.memory.visits("blue Ford F150")) == 2
    assert "second visit today" in a.events[-1]["message"]
    assert "repeat_visit" in rules_fired(a)


def test_one_missed_detection_does_not_end_a_visit():
    a = run(obs("12:00:00", "bus station", "blue truck"), obs("12:01:00", "bus station", "empty"),
            obs("12:02:00", "bus station", "blue truck"))
    assert len(a.memory.visits("blue truck")) == 1


def test_departure_after_two_misses():
    a = run(obs("12:00:00", "bus station", "blue truck"), obs("12:01:00", "bus station", "empty"),
            obs("12:02:00", "bus station", "empty"))
    assert a.events[-1]["kind"] == "departure"


def test_loitering_alert_at_midnight():
    a = run(*[obs(t, "academy entrance", "a person by the door") for t in ("00:00:00", "00:00:30", "00:01:00")])
    alert = next(x for x in a.alerts if x["rule"] == "loitering_at_night")
    assert alert["message"] == "Person loitering at academy entrance, 00:01."
    assert alert["severity"] == "high" and alert["recommendation"]


def test_gap_in_coverage_is_not_loitering():
    a = run(obs("23:00:00", "academy entrance", "a person"), obs("23:20:00", "academy entrance", "a person"))
    assert "loitering_at_night" not in rules_fired(a)


def test_person_in_daytime_raises_nothing():
    a = run(*[obs(t, "academy entrance", "a person") for t in ("10:00:00", "10:02:00", "10:04:00")])
    assert a.alerts == []


def test_alerts_are_not_repeated_within_cooldown():
    a = run(*[obs(f"23:0{i}:00", "lawn walkway", "a person") for i in range(5)])
    assert rules_fired(a).count("person_at_night") == 1


def test_emergency_and_telemetry_alerts():
    a = run(obs("11:00:00", "main parking", "smoke above the cars", altitude_m=10, battery_pct=12))
    assert {"fire_or_smoke", "low_altitude", "low_battery"} <= set(rules_fired(a))


def test_disabled_rule_is_silent():
    cfg = load_rules()
    for r in cfg["rules"]:
        r["enabled"] = False
    a = Analyst(ZONES, cfg)
    a.ingest(obs("23:00:00", "access road", "a truck and smoke"))
    assert a.alerts == []


def test_window_crossing_midnight():
    assert in_window("2018-03-07T23:00:00", ["22:00", "06:00"])
    assert in_window("2018-03-08T01:00:00", ["22:00", "06:00"])
    assert not in_window("2018-03-08T06:00:00", ["22:00", "06:00"])


def test_text_parser():
    objs = parse_objects("A grey pickup truck and three people near two cars")
    assert [o["type"] for o in objs].count("person") == 3
    assert [o["type"] for o in objs].count("truck") == 1
    assert parse_objects("no people here") == []
    assert parse_objects("The forecourt is empty. The pickup that waited here earlier has gone.") == []
    truck = parse_objects("A blue Ford F150 truck waiting beside the shelter.")
    assert truck[0]["model"] == "Ford F150" and truck[0]["color"] == "blue"


def test_drill_scenario_fires_expected_rules():
    a = analyse(load_simulation(ZONES)[1], ZONES)
    assert {"loitering_at_night", "repeat_visit", "fire_or_smoke", "low_battery"} <= set(rules_fired(a))


def test_index_by_object_time_and_location(db):
    q = lambda **kw: [f["clock"] for f in index.query_frames("patrol", path=db, **kw)]
    assert q(query="trucks") == ["12:00"]
    assert q(query="people") == ["12:05"]
    assert q(query="red truck") == []  # colour and type must match the same object
    assert q(query="shelter") == ["12:00"]  # falls back to full-text search
    assert q(start="12:01", end="13:00") == ["12:05"]
    assert q(location="access road") == ["13:10"]
    assert len(index.query_events("patrol", query="show all truck events", path=db)) == 1


def test_invented_zone_filter_is_dropped():
    plan = agent.ground_plan(
        [{"tool": "search_events", "args": {"query": "blue truck", "location": "main parking", "start": "21:30"}}],
        "How many times did the blue truck come?", [], ["main parking", "bus station"])
    assert plan[0]["tool"] == "vehicle_history"
    assert "location" not in plan[0]["args"] and "start" not in plan[0]["args"]


def test_vehicle_follow_up_keeps_only_that_vehicle_alerts():
    alerts = [{"message": "Blue Ford F150 at bus station at night, 23:54."},
              {"message": "Person in a dark hoodie on site at night at academy entrance, 00:00."}]
    kept = agent.focus_alerts([("list_alerts", alerts)], "What alerts did that truck trigger?",
                              [{"role": "assistant", "content": "The blue Ford F150 made 2 visits."}])
    assert [a["message"] for a in kept[0][1]] == [alerts[0]["message"]]
    assert agent.focus_alerts([("list_alerts", alerts)], "Which alert matters most?", [])[0][1] == alerts


def test_named_zone_is_kept():
    plan = agent.ground_plan([{"tool": "zone_report", "args": {"location": "academy entrance"}}],
                             "What happened at the academy entrance?", [], ["academy entrance", "bus station"])
    assert plan[0]["args"]["location"] == "academy entrance"


def test_walking_past_on_the_road_is_not_an_alert():
    frames = []
    for t in ("16:57:00",):
        o = obs(t, "access road", "three people")
        for p in o["objects"]:
            p["action"] = "walking"
        frames.append(o)
    assert "people_on_road" not in rules_fired(run(*frames))
    standing = obs("11:06:00", "access road", "three people")
    for p in standing["objects"]:
        p["action"] = "standing with the group"
    assert "people_on_road" in rules_fired(run(standing))


def test_offline_answers(db, monkeypatch):
    monkeypatch.setattr(llm, "providers", lambda: [])
    r = agent.answer("show all truck events", path=db)
    assert "Blue truck spotted at bus station, 12:00." in r["text"] and r["frame_ids"] == [1]
    assert "van" in agent.answer("What objects were in the video?", path=db)["text"]


def test_model_plan_is_executed(db, monkeypatch):
    monkeypatch.setattr(llm, "providers", lambda: ["groq"])
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {"calls": [{"tool": "zone_report", "args": {"location": "entrance"}}]})
    seen = {}
    monkeypatch.setattr(llm, "ask", lambda prompt, **k: seen.setdefault("p", prompt) and "Two people.")
    r = agent.answer("How busy was the entrance?", path=db)
    assert r["text"] == "Two people." and "academy entrance" in seen["p"]


def test_tracker_links_stationary_objects():
    f1 = [{"type": "car", "ref": (0.5, 0.5), "size": 0.05}]
    f2 = [{"type": "car", "ref": (0.51, 0.5), "size": 0.05}, {"type": "car", "ref": (0.9, 0.9), "size": 0.05}]
    assert len(link([f1, f2])) == 2
    assert f2[0]["motion"] == "parked" and "motion" not in f2[1]


def test_detailed_attributes_reach_logs_and_context():
    a = run(obs("12:00:00", "academy entrance", "A person in a red jacket walking towards the doors."),
            obs("12:01:00", "academy entrance", "Two people standing by the doors."))
    assert a.events[0]["message"] == "Person in a red jacket spotted at academy entrance, 12:00."
    assert "Walking towards the doors" in a.events[0]["context"]
    assert any("was 1" in n for n in a.frames[1]["context"]["notes"])


def test_estimated_make_does_not_split_a_vehicle_history():
    f = [obs(t, "bus station", "white truck") for t in ("12:00:00", "12:01:00")]
    f[0]["objects"][0]["make"] = "Ford F-150"
    f[1]["objects"][0]["make"] = "Ford Ranger"
    assert len(run(*f).memory.entities) == 1


def test_zone_change_on_the_same_trip_is_one_visit(tmp_path):
    path = tmp_path / "drill.db"
    index.reset(path)
    a = analyse(load_simulation(ZONES)[1], ZONES)
    index.save_scenario("drill", a, {"summary": a.summary()}, path)
    trip = agent.Tools("drill", path).vehicle_history({"query": "blue truck"})["trips"]["blue Ford F150"]
    assert trip["visits"] == 2 and trip["visit_times"] == ["21:32", "23:50 to 23:54"]


def test_search_by_attribute(tmp_path):
    path = tmp_path / "i.db"
    index.reset(path)
    a = run(obs("12:00:00", "access road", "A red sedan driving in."), obs("12:05:00", "access road", "A person in a blue jacket."))
    index.save_scenario("patrol", a, {}, path)
    assert [f["clock"] for f in index.query_frames("patrol", "red sedan", path=path)] == ["12:00"]
    assert [f["clock"] for f in index.query_frames("patrol", "jacket", path=path)] == ["12:05"]

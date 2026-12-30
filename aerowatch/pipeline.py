"""Replay observations through the analyst and write the index."""
from __future__ import annotations

import json
from pathlib import Path

from aerowatch import config, index, llm
from aerowatch.alerts import load_rules, priority
from aerowatch.analyst import Analyst
from aerowatch.simulate import load_simulation


SCHEMA_VERSION = "3"


def load_patrol(path: Path = config.PATROL_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_observations(scenario: str = "patrol") -> list[dict]:
    if scenario == "drill":
        return load_simulation(load_patrol()["zones"])[1]
    return json.loads(config.OBSERVATIONS_PATH.read_text(encoding="utf-8"))["observations"]


def analyse(observations: list[dict], zones: dict, rules: dict | None = None) -> Analyst:
    analyst = Analyst(zones, rules)
    for obs in observations:
        analyst.ingest(obs)
    return analyst


def ai_summary(analyst: Analyst, fallback: str, title: str = "this drone patrol") -> str:
    alerts = [a["message"] for a in sorted(analyst.alerts, key=priority)
              if a["rule"] not in ("low_altitude", "low_battery")][:5]
    notable = [e["message"] for e in analyst.events if e["kind"] in ("arrival", "activity")][:24]
    prompt = (
        f"Write exactly one natural sentence (under 40 words) summarising {title} for the property owner. "
        "Mention the two most important alerts and one notable vehicle movement, with their times, in your own words. "
        "Use only these facts and keep their meaning exact.\n"
        f"Overview: {fallback}\nAlerts, most important first: {json.dumps(alerts)}\nVehicle events: {json.dumps(notable)}\n"
        'Return JSON: {"summary": "..."}'
    )
    reply = llm.ask_json(prompt, max_tokens=2500, cache=True, prefer="gemini")
    text = " ".join(str(reply.get("summary", "")).split()) if isinstance(reply, dict) else ""
    if not text:
        reply = llm.ask_json(prompt, max_tokens=2500, prefer="groq")
        text = " ".join(str(reply.get("summary", "")).split()) if isinstance(reply, dict) else ""
    return text if text.endswith(".") else fallback


def run(use_llm: bool = True, path: Path = config.DB_PATH) -> dict[str, Analyst]:
    patrol = load_patrol()
    rules = load_rules()
    data = json.loads(config.OBSERVATIONS_PATH.read_text(encoding="utf-8"))
    sim, drill = load_simulation(patrol["zones"])
    scenarios = {
        "patrol": (data["observations"], f"Recorded patrol, {patrol['patrol_date']}", patrol["notes"]),
        "drill": (drill, sim["name"], sim["notes"]),
    }
    results, metas = {}, {}
    for name, (obs, title, notes) in scenarios.items():
        analyst = results[name] = analyse(obs, patrol["zones"], rules)
        summary = analyst.summary()
        if use_llm:
            summary = ai_summary(analyst, summary, title)
        metas[name] = {"title": title, "notes": notes, "summary": summary, "property": patrol["property"],
                       "source": patrol["source"], "verification": json.dumps(data.get("verification", {})), "schema": SCHEMA_VERSION}
    tmp = Path(path).with_suffix(".tmp")
    index.reset(tmp)
    for name, analyst in results.items():
        index.save_scenario(name, analyst, metas[name], tmp)
    tmp.replace(path)
    return results

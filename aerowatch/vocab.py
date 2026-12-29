"""Object vocabulary shared by detection, analysis, search and the dashboard."""
from __future__ import annotations

import re
from collections import Counter

VEHICLES = {"car", "van", "truck", "bus", "motorcycle", "bicycle", "machinery"}
DISTINCT_TYPES = {"truck", "bus", "van", "motorcycle", "machinery"}
COLORS = ["white", "black", "gray", "red", "orange", "yellow", "green", "blue"]

SYNONYMS = {
    "people": "person", "persons": "person", "pedestrian": "person", "pedestrians": "person",
    "human": "person", "humans": "person", "man": "person", "woman": "person", "someone": "person",
    "cars": "car", "trucks": "truck", "lorry": "truck", "pickup": "truck", "buses": "bus",
    "coach": "bus", "vans": "van", "minivan": "van", "motorcycles": "motorcycle", "bicycles": "bicycle",
    "bike": "bicycle", "bikes": "bicycle", "grey": "gray", "suvs": "suv", "sedans": "sedan", "hatchbacks": "hatchback", "lift": "machinery",
}


def identity(obj: dict) -> str:
    """Stable key for matching a vehicle across the day."""
    kind = obj["type"]
    if kind == "person":
        return "person"
    name = obj.get("model") or kind
    color = obj.get("color") or "unknown"
    return f"{color} {name}" if color != "unknown" else name


def label(obj: dict) -> str:
    """The most descriptive name available for display."""
    if obj.get("name"):
        return obj["name"]
    kind = obj["type"]
    if kind == "person":
        return f"person in {obj['wearing']}" if obj.get("wearing") else "person"
    name = obj.get("make") or obj.get("model") or obj.get("body") or kind
    color = obj.get("color") or "unknown"
    return f"{color} {name}" if color != "unknown" else name


def plural(kind: str, n: int) -> str:
    if kind.startswith("person in "):
        return kind if n == 1 else "people" + kind[6:]
    if kind.endswith("machinery"):
        kind = kind[:-9] + "machine"
    if n == 1:
        return kind
    if kind.endswith("person"):
        return kind[:-6] + "people"
    if kind.endswith("bus"):
        return kind + "es"
    return kind + "s"


def count_phrase(n: int, kind: str) -> str:
    return f"{n} {plural(kind, n)}"


def counts(objects: list[dict]) -> Counter:
    return Counter(o["type"] for o in objects)


def join(parts: list[str]) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def describe(objects: list[dict], location: str) -> str:
    if not objects:
        return f"No people or vehicles at the {location}."
    c = counts(objects)
    parts = [count_phrase(n, k) for k, n in c.most_common()]
    text = f"{cap(join(parts))} at the {location}."
    named = [label(o) for o in objects if o["type"] in DISTINCT_TYPES or o.get("model")]
    if named and len(named) <= 4:
        text += f" Includes {join(sorted(set(named)))}."
    return text


def normalise(text: str) -> list[str]:
    return [SYNONYMS.get(w, w) for w in re.findall(r"[a-z0-9]+", text.lower())]


def attributes(o: dict) -> str:
    return " | ".join(str(o[k]).lower() for k in ("motion", "body", "make", "model", "wearing", "carrying", "pose", "action") if o.get(k))


def search_text(objects: list[dict]) -> str:
    terms: set[str] = set()
    for o in objects:
        terms.add(o["type"])
        terms.add(label(o).lower())
        if o["type"] in VEHICLES:
            terms.add("vehicle")
        terms.update(attributes(o).split(" | "))
        terms.discard("")
    return " | ".join(sorted(terms))

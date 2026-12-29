import copy
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from aerowatch import agent, config, index, llm, pipeline
from aerowatch.alerts import load_rules, priority
from aerowatch.render import PALETTE, annotate
from aerowatch.simulate import make_observation, parse_objects
from aerowatch.vocab import cap, count_phrase, counts, join, label

st.set_page_config(page_title="AeroWatch", layout="wide")
st.markdown("""
<style>
.block-container {padding-top: 2.5rem; max-width: 1400px;}
h1 {font-size: 1.7rem !important; padding: 0 !important;}
h3 {font-size: 1.2rem !important;}
.sev {font-weight: 600; margin-right: .5rem;}
.sev-high {color: #e5484d;} .sev-medium {color: #d9822b;} .sev-low {color: #8a8f98;}
</style>""", unsafe_allow_html=True)

if "summary" not in (index.get_meta("patrol") if config.DB_PATH.exists() else {}):
    pipeline.run(use_llm=False)

patrol = pipeline.load_patrol()
ZONES = patrol["zones"]


@st.cache_data(show_spinner=False)
def load(scenario):
    return {"meta": index.get_meta(scenario), "frames": index.query_frames(scenario),
            "events": index.query_events(scenario), "alerts": index.list_alerts(scenario),
            "entities": index.list_entities(scenario), "stats": index.object_stats(scenario)}


@st.cache_data(show_spinner=False, max_entries=200)
def picture(path, objects, outline, boxes=True, only=""):
    return annotate(config.ROOT / path, json.loads(objects), json.loads(outline), boxes, only)


def show_frame(f, boxes=True, only="", outline=True):
    if f.get("image_path") and (config.ROOT / f["image_path"]).exists():
        st.image(picture(f["image_path"], json.dumps(f["objects"]), json.dumps(f.get("outline") if outline else []),
                         boxes, only), width="stretch")


def tally(objects):
    return join([count_phrase(n, k) for k, n in counts(objects).most_common()]) or "Nothing detected"


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;")


def alert_card(a, frames=None, expand=False):
    with st.container(border=True):
        st.markdown(f"<span class='sev sev-{a['severity']}'>{cap(a['severity'])}</span><b>{esc(a['message'])}</b>",
                    unsafe_allow_html=True)
        st.write(a["recommendation"])
        f = frames.get(a["frame_id"]) if frames else None
        if f and f.get("image_path"):
            with st.expander("Evidence", expanded=expand):
                st.caption(a["evidence"])
                show_frame(f)
        else:
            st.caption(a["evidence"])


def site_map(active=None, alert_counts=None):
    rows = [{"zone": cap(z), "x": m["x"], "y": m["y"], "state": "Drone here" if z == active else
             ("Alert" if (alert_counts or {}).get(z) else "Clear"),
             "text": cap(z) + (f" ({alert_counts[z]})" if (alert_counts or {}).get(z) else "")} for z, m in ZONES.items()]
    base = alt.Chart(pd.DataFrame(rows)).encode(x=alt.X("x:Q", scale=alt.Scale(domain=[0.1, 1.05]), axis=None),
                                                y=alt.Y("y:Q", scale=alt.Scale(domain=[0.95, 0.05]), axis=None))
    dots = base.mark_circle(size=260, opacity=1).encode(color=alt.Color(
        "state:N", scale=alt.Scale(domain=["Drone here", "Alert", "Clear"], range=["#3b82f6", "#e5484d", "#9aa0a6"]), legend=None))
    text = base.mark_text(dy=22, fontSize=13, color="#8a8f98").encode(text="text:N")
    st.altair_chart((dots + text).properties(height=230).configure_view(strokeWidth=0), width="stretch")


st.title(f"AeroWatch at {patrol['property']}")
scenario = st.radio("Patrol", ["patrol", "drill"], horizontal=True, label_visibility="collapsed",
                    format_func=lambda s: load(s)["meta"]["title"])
data = load(scenario)
frames, events, alerts = data["frames"], data["events"], data["alerts"]
by_id = {f["frame_id"]: f for f in frames}
locations = sorted({f["location"] for f in frames})

st.markdown(f"<p style='font-size:1.15rem;max-width:60rem'>{esc(data['meta']['summary'])}</p>", unsafe_allow_html=True)
high = sum(a["severity"] == "high" for a in alerts)
st.write(f"{count_phrase(len(alerts), 'alert')}{f' ({high} high)' if high else ''}, {count_phrase(len(events), 'event')}, "
         f"{count_phrase(len(frames), 'frame')} across {count_phrase(len(locations), 'zone')}.")

tab_over, tab_live, tab_search, tab_veh, tab_ask, tab_how = st.tabs(
    ["Overview", "Live replay", "Search", "Vehicles", "Ask", "Detection"])

with tab_over:
    left, right = st.columns([1, 1.1], gap="large")
    with left:
        st.subheader("Alerts")
        if not alerts:
            st.write("No alerts on this patrol.")
        for a in sorted(alerts, key=priority):
            alert_card(a, by_id)
    with right:
        st.subheader("Alerts by zone")
        site_map(alert_counts=Counter(a["location"] for a in alerts))
        st.subheader("Event log")
        kinds = sorted({e["object_type"] for e in events})
        pick = st.pills("Object", kinds, selection_mode="multi", key=f"ev_{scenario}")
        shown = [e for e in events if not pick or e["object_type"] in pick]
        st.dataframe(pd.DataFrame([{"Time": e["clock"], "Zone": e["location"], "Log": e["message"]} for e in shown]),
                     hide_index=True, width="stretch", height=420,
                     column_config={"Time": st.column_config.TextColumn(width="small"),
                                    "Log": st.column_config.TextColumn(width="large")})
    st.subheader("People seen per zone")
    df = pd.DataFrame([{"time": f["timestamp"], "zone": f["location"], "people": counts(f["objects"]).get("person", 0),
                        "session": "Morning" if "06" <= f["clock"] < "14" else "Later"} for f in frames])
    chart = alt.Chart(df).mark_line(point=True).encode(
        x=alt.X("time:T", title=None, axis=alt.Axis(format="%H:%M", grid=False)),
        y=alt.Y("people:Q", title=None, axis=alt.Axis(tickMinStep=1, domain=False, ticks=False)),
        color=alt.Color("zone:N", title=None), detail="session:N",
        tooltip=["zone", alt.Tooltip("time:T", format="%H:%M"), "people"]).properties(height=240)
    st.altair_chart(chart.configure_view(strokeWidth=0), width="stretch")

with tab_live:
    key = f"live_{scenario}"
    base_rules = load_rules()
    with st.expander("Adjust rules"):
        rules = copy.deepcopy(base_rules)
        c1, c2, c3 = st.columns(3)
        rules["windows"]["after_hours"][0] = c1.time_input(
            "Site closes at", datetime.strptime(rules["windows"]["after_hours"][0], "%H:%M").time()).strftime("%H:%M")
        crowd = next(r for r in rules["rules"] if r["id"] == "gathering")
        crowd["min_count"] = c2.number_input("Gathering size", 2, 50, crowd["min_count"])
        off = c3.multiselect("Rules turned off", [r["id"] for r in rules["rules"]], format_func=lambda s: s.replace("_", " "))
        for r in rules["rules"]:
            r["enabled"] = r["id"] not in off

    sig = json.dumps(rules, sort_keys=True)
    state = st.session_state.get(key)
    if not state or state["sig"] != sig:
        state = st.session_state[key] = {"sig": sig, "analyst": pipeline.analyse([], ZONES, rules), "pos": 0, "extra": 0}
    live = state["analyst"]
    source = pipeline.load_observations(scenario)

    def advance(n):
        for o in source[state["pos"]:state["pos"] + n]:
            live.ingest(o)
        state["pos"] = min(len(source), state["pos"] + n)

    b = st.columns([1, 1, 1, 1, 3])
    done = state["pos"] >= len(source)
    if b[0].button("Next frame", type="primary", disabled=done, width="stretch"):
        advance(1)
    if b[1].button("Next 10", disabled=done, width="stretch"):
        advance(10)
    if b[2].button("Run to end", disabled=done, width="stretch"):
        advance(len(source))
    if b[3].button("Restart", width="stretch"):
        del st.session_state[key]
        st.rerun()
    b[4].progress(state["pos"] / len(source), text=f"{state['pos']} of {len(source)} frames processed")

    left, right = st.columns([1.4, 1], gap="large")
    with left:
        if live.frames:
            f = live.frames[-1]
            st.subheader(f"{f['clock']} at {f['location']}")
            show_frame(f)
            st.write(f["description"])
            m = st.columns(3)
            m[0].metric("Altitude", f"{f['altitude_m']:g} m")
            m[1].metric("Battery", f"{f['battery_pct']:g}%")
            m[2].metric("Objects", len(f["objects"]))
            site_map(active=f["location"], alert_counts=Counter(a["location"] for a in live.alerts))
        else:
            st.write("The replay has not started. Press Next frame to feed the first observation to the analyst.")

        with st.expander("Send a custom frame", expanded=not live.frames and scenario == "drill"):
            last = datetime.fromisoformat(live.frames[-1]["timestamp"]) if live.frames else datetime.fromisoformat(source[0]["timestamp"])
            with st.form(f"inject_{scenario}"):
                c1, c2 = st.columns(2)
                where = c1.selectbox("Zone", list(ZONES))
                when = c2.time_input("Time", (last + timedelta(minutes=1)).time().replace(second=0))
                text = st.text_input("What the drone sees", "A blue Ford F150 truck and two people")
                c3, c4, c5 = st.columns(3)
                hold = c3.number_input("Stays for (minutes)", 0, 30, 2)
                altitude = c4.number_input("Altitude (m)", 1, 200, 40)
                battery = c5.number_input("Battery (%)", 1, 100, 80)
                if st.form_submit_button("Send frame"):
                    start = datetime.combine(last.date(), when)
                    if start < last - timedelta(hours=12):
                        start += timedelta(days=1)
                    for i in range(int(hold) + 1):
                        state["extra"] += 1
                        o = make_observation((start + timedelta(minutes=i)).isoformat(), where, text, ZONES,
                                             altitude, battery, "custom")
                        o["frame_id"] = 10000 + state["extra"]
                        live.ingest(o)
                    st.rerun()
            st.caption("Recognised: " + (join(sorted({label(o) for o in parse_objects(text)})) or "no objects"))
    with right:
        st.subheader(f"Alerts ({len(live.alerts)})")
        for a in reversed(live.alerts[-6:]):
            alert_card(a)
        if not live.alerts:
            st.write("None so far.")
        st.subheader("Log")
        st.markdown("\n".join(f"- {e['message']}" for e in reversed(live.events[-12:])) or "Nothing logged yet.")

with tab_search:
    with st.form(f"search_{scenario}"):
        c = st.columns([2, 1.3, 1, 1, 0.8], vertical_alignment="bottom")
        q = c[0].text_input("Object or keyword", placeholder="white bus")
        loc = c[1].selectbox("Zone", [""] + locations, format_func=lambda s: s or "All zones")
        t0 = c[2].text_input("From", placeholder=frames[0]["clock"])
        t1 = c[3].text_input("To", placeholder=frames[-1]["clock"])
        c[4].form_submit_button("Search", width="stretch")
    bad = [t for t in (t0, t1) if t.strip() and not re.fullmatch(r"\d{1,2}(:\d{2})?", t.strip())]
    if bad:
        st.error("Enter times as HH:MM, for example 10:45.")
    else:
        t0, t1 = agent._clock(t0), agent._clock(t1)
        hits = index.query_frames(scenario, q, t0, t1, loc)
        evs = index.query_events(scenario, q, t0, t1, loc)
        if hits or evs:
            st.write(f"{count_phrase(len(hits), 'frame')} and {count_phrase(len(evs), 'event')} match.")
        else:
            st.write("Nothing matches this search. Try fewer words or a wider time range.")
        if hits:
            left, right = st.columns([1.6, 1], gap="large")
            with right:
                ids = {h["frame_id"]: h for h in hits}
                fid = st.selectbox("Frame", list(ids), format_func=lambda i: f"{ids[i]['clock']} {ids[i]['location']} (#{i})")
                f = ids[fid]
                st.write(f["description"])
                st.write(f"**Detected:** {tally(f['objects'])}")
                if f.get("activity"):
                    st.write(f"**Activity:** {f['activity']}")
                st.write(f"**Telemetry:** `{f['timestamp'].replace('T', ' ')}`, {f['altitude_m']:g} m, battery {f['battery_pct']:g}%")
                if f["image_path"]:
                    boxes = st.toggle("Show detections", True)
                    only = st.selectbox("Highlight", [""] + sorted(counts(f["objects"])), format_func=lambda s: s or "Everything")
                    wide = st.toggle("Show full drone view", False)
            with left:
                if f["image_path"]:
                    if wide:
                        st.image(str(config.ROOT / f["overview_path"]), width="stretch")
                    else:
                        show_frame(f, boxes, only)
                    legend = "  ".join(f"<span style='color:{PALETTE.get(k, '#888')}'>■</span> {k}" for k in sorted(counts(f["objects"])))
                    st.markdown(legend, unsafe_allow_html=True)
                else:
                    st.info("This is a simulated frame, so there is no image.")
            if f["objects"] and "bbox" in f["objects"][0]:
                with st.expander("Detections in this frame"):
                    st.dataframe(pd.DataFrame([{"Object": label(o), "State": o.get("motion", ""),
                                                "Confidence": o["confidence"], "Checked by VLM": bool(o.get("verified"))}
                                               for o in f["objects"]]), hide_index=True, width="stretch")
        if evs:
            st.dataframe(pd.DataFrame([{"Time": e["clock"], "Zone": e["location"], "Log": e["message"]} for e in evs]),
                         hide_index=True, width="stretch")

with tab_veh:
    groups = defaultdict(list)
    for e in data["entities"]:
        groups[e["label"]].append(e)
    if not groups:
        st.write("No vehicles were followed on this patrol.")
    else:
        st.caption("Vehicles are matched by colour and type. Two similar vehicles can share one history.")
        order = sorted(groups, key=lambda k: (-len(groups[k]), k))
        left, right = st.columns([1, 1.3], gap="large")
        with left:
            name = st.selectbox("Vehicle", order, format_func=lambda k: f"{cap(k)} ({count_phrase(len(groups[k]), 'visit')})")
            visits = sorted(groups[name], key=lambda v: v["first_seen"])
            st.dataframe(pd.DataFrame([{"Zone": v["location"], "Arrived": v["first_seen"][11:16],
                                        "Last seen": v["last_seen"][11:16]} for v in visits]), hide_index=True, width="stretch")
            st.subheader("Most frequent")
            st.dataframe(pd.DataFrame([{"Vehicle": cap(k), "Visits": len(groups[k]),
                                        "Zones": ", ".join(sorted({v["location"] for v in groups[k]}))} for k in order[:10]]),
                         hide_index=True, width="stretch")
        with right:
            v = visits[0]
            if len(visits) > 1:
                v = visits[st.select_slider("Visit", range(len(visits)), format_func=lambda i: visits[i]["first_seen"][11:16])]
            f = by_id[v["frame_id"]]
            if f["image_path"]:
                show_frame({**f, "objects": [o for o in f["objects"] if label(o) == name]})
            st.write(f["description"])

with tab_ask:
    chat = st.session_state.setdefault(f"chat_{scenario}", [])
    examples = (["What objects were in the video?", "Show all bus events", "What happened at the academy entrance?",
                 "Which alert matters most and what should I do?"] if scenario == "patrol" else
                ["What happened at midnight?", "How many times did the blue truck come?", "Was there a fire?",
                 "What should the guard do first?"])
    asked = None
    cols = st.columns(2) + st.columns(2)
    for col, ex in zip(cols, examples):
        if col.button(ex, key=f"ex_{scenario}_{ex}", width="stretch"):
            asked = ex
    if llm.provider_name() == "local":
        st.caption("No API key is set, so answers come from keyword matching.")
    asked = st.chat_input("Ask about this patrol", key=f"ci_{scenario}") or asked
    if asked:
        with st.spinner("Checking the patrol index"):
            r = agent.answer(asked, scenario, chat)
        chat += [{"role": "user", "content": asked}, {"role": "assistant", "content": r["text"], "meta": r}]
    for msg in chat:
        with st.chat_message(msg["role"]):
            st.write(msg["content"])
            meta = msg.get("meta")
            if meta:
                pics = [by_id[i] for i in meta["frame_ids"] if by_id.get(i, {}).get("image_path")]
                if pics:
                    for col, f in zip(st.columns(3), pics):
                        with col:
                            show_frame(f)
                            st.caption(f"{f['clock']} {f['location']}")
                st.caption("Looked up: " + ", ".join(t.replace("_", " ") for t in meta["tools"]))
    if chat and st.button("Clear chat"):
        chat.clear()
        st.rerun()

with tab_how:
    ver = json.loads(data["meta"].get("verification", "{}"))
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("How frames are analysed")
        st.markdown(
            "1. Keyframes are read from the 4K drone video about once a minute.\n"
            "2. A YOLO11s model trained on VisDrone finds people and vehicles. A COCO YOLOv8s adds large-vehicle candidates.\n"
            "3. Each frame is aligned to a reference view, and objects are assigned to campus zones.\n"
            "4. Objects that stay in place across frames are linked into one track.\n"
            "5. A vision-language model checks one crop per uncertain track and describes the busiest view of each zone.\n"
            "6. The analyst reads observations in order, updates its memory, and raises alerts as they happen.")
        cmp_path = config.DATA / "detector_comparison.json"
        if cmp_path.exists():
            cmp = json.loads(cmp_path.read_text())
            st.subheader(f"Detections over {cmp['frames']} keyframes")
            st.dataframe(pd.DataFrame([{"Detector": n, "People": cmp[k].get("person", 0), "Vehicles": cmp[k].get("vehicle", 0)}
                                       for n, k in (("VisDrone YOLO11s", "aerial"), ("COCO YOLOv8s", "general"))]),
                         hide_index=True, width="stretch")
        st.subheader("Objects in this patrol")
        st.dataframe(pd.DataFrame([{"Type": s["type"], "Frames": s["frames"], "Most in one frame": s["peak"]}
                                   for s in data["stats"]]), hide_index=True, width="stretch")
    with right:
        st.subheader("Model review of detections")
        if ver.get("checked"):
            st.write(f"Of {ver['checked']} uncertain tracks, {ver['relabelled']} were relabelled and "
                     f"{ver['rejected']} were rejected as buildings or other non-vehicles.")
            sheet = config.FRAMES / "verify_sheet.jpg"
            if sheet.exists():
                st.image(str(sheet), width="stretch")
            st.dataframe(pd.DataFrame([{"#": i + 1, "Detector": e["before"], "Reviewer": e["after"],
                                        "Detail": f"{e['color']} {e['detail']}"} for i, e in enumerate(ver["examples"])]),
                         hide_index=True, width="stretch")
        else:
            st.write("This run did not use model review.")

st.caption(data["meta"]["notes"] + " Footage: [MEVA](https://mevadata.org/), Kitware and IARPA, CC BY 4.0.")

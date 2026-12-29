# Design notes

## Feature spec

A property owner cannot watch hours of drone video. AeroWatch watches it for them, remembers what happened earlier in the day, and tells them when something needs action.

1. Log people and vehicles with place, time and history, for example a vehicle returning for a second visit.
2. Raise security and safety alerts as frames arrive, each with evidence and a recommended action.
3. Keep every frame searchable by object, time and zone, and answer follow-up questions.

## Decisions

**Split perception from analysis.** Detection is slow (about 4 seconds per 4K frame on CPU) and analysis is nearly instant. Perception writes `observations.json` once. The analyst only reads observations, so rules can be changed and replayed immediately, the same code handles real and simulated frames, and the deployed app stays small.

**Zones inside a wide view.** Each 4K frame covers several parts of the campus. Zones are outlined once per flight and moved onto later frames with a homography. An object belongs to the zone under its centre, and each zone becomes its own indexed frame.

**Two detectors and a reviewer.** On 33 keyframes at confidence 0.35:

| Detector | People | Vehicles |
| --- | --- | --- |
| VisDrone YOLO11s | 325 | 1,530 |
| COCO YOLOv8s | 30 | 1,071 |

The aerial model is the primary detector. The COCO model only proposes large vehicles. Both confuse similar classes: a coach bus was labelled a truck, a boom lift was labelled a truck or tricycle, and the bus shelter was labelled a bus. Uncertain tracks are therefore shown to a vision-language model, 12 crops per request. Of 50 tracks checked in 5 requests, 17 were relabelled and 9 rejected. The verdict applies to every frame of the track.

**Focused captions.** Early captions began with "An aerial view shows" and described things outside the zone. The area outside the zone is now darkened and the detector counts are included in the prompt. At first only the busiest view of each zone per flight was captioned, and the rest read like "1 car at the academy entrance". Now every frame is described. Up to three consecutive views of one zone go in a single request (41 requests for 97 frames), so the model can say what changed. Each frame gets an activity, observations, an assessment and an action and place for its main subjects.

**Object attributes.** One crop per track is described, 20 crops per request: body style, likely make and visible features for vehicles, clothing and pose for people. Makes are estimates and are labelled as such. They are used for display only. Matching across the day still uses colour and type, because the same parked truck was called a Ram 1500 in one flight and a Chevrolet Silverado in another.

**Video.** One real excerpt per flight is tracked every 1.5 seconds. Camera drift is removed before deciding that something moved, and a vehicle only counts as moving if its original spot is empty. The clip summary is built from that measurement, because free-form summaries came back vague.

**Conservative memory.** The first version followed every car by colour and produced 74 events, many claiming that a parked truck had made four visits. Now only distinctive vehicles are followed individually, a parked vehicle is assumed to stay through gaps in coverage, absence seen from a different viewpoint is ignored, and one missed detection is tolerated. This cut the log to 30 events. Adding activity events brought it to 41.

**Rules as data.** `data/rules.json` holds 13 rules of five kinds: presence, dwell, repeat visit, telemetry and keyword. Each has a cooldown. Alerts come from deterministic rules so they are fast, testable and explainable. The language model is used for perception review, summaries and questions.

**Tool-using Q&A.** The model picks up to three lookups (events, frames, alerts, vehicle history, object statistics, zone report), then answers from their results. Counting happens in SQL. If no model is available, a keyword planner uses the same tools.

## Results

- Recorded patrol: 97 frames, 41 events, 7 alerts, 11 video clips.
  - "White Prevost H3-45 bus spotted at bus station, 17:00. Earlier seen at access road, 16:59."
  - "5 people standing on access road, 11:06." Recommendation: "Ask them to move to the footpath or have staff slow incoming traffic."
- Night drill: 14 frames, 8 events, 8 alerts.
  - "Person in a dark hoodie loitering at academy entrance, 00:01."
  - "Blue Ford F150 is back at bus station, 23:54 (visit 2 today)."

## Testing

`tests/test_analyst.py` covers logging, repeat visits, missed detections, midnight loitering, cooldowns, emergencies, telemetry, search and both Q&A paths. The Live replay page accepts custom frames and rule changes for manual testing.

## Scaling

- `Analyst.ingest` is a pure streaming step with state per site, so sites can be sharded across workers behind a queue.
- Sample adaptively: skip frames with no motion and raise the rate after an alert.
- The reviewer cost grows with uncertain tracks, and batching divides requests by 12.
- SQLite maps directly to Postgres with the same indexes. Frames belong in object storage.
- Expire old visits from memory and keep them only in the database.

## Limits and next steps

- MEVA drone footage has no labels, so detection counts were checked by eye and no precision or recall is reported.
- Vehicles are matched by colour and type. An appearance embedding would separate look-alikes.
- One-minute sampling cannot follow moving people. Denser sampling with a tracker would.
- Zones are drawn per flight. With real GPS and gimbal angles they could be projected from a map.
- Night and emergency behaviour is only exercised on simulated frames.

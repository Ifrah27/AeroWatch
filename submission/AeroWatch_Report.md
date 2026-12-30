# AeroWatch: A Drone Security Analyst Agent

**Ifrah Qureshi** · FlytBase Agentic AI Engineer assignment

Live demo: [aerowatch-eosin.vercel.app](https://aerowatch-eosin.vercel.app)

![AeroWatch dashboard](images/dashboard.jpg)

*Figure 1. The AeroWatch dashboard showing the recorded patrol.*

## 1. Summary

AeroWatch watches a campus through a docked drone. It reads video frames and telemetry in time order, remembers what happened earlier in the day, raises alerts when something needs attention, and keeps every frame searchable. The owner can also ask questions about the patrol in plain language.

The demo has two scenarios on the same campus:

| Scenario | Source | Frames | Events | Alerts |
| --- | --- | --- | --- | --- |
| Recorded patrol (10:42 to 17:34) | Real 4K drone footage from the MEVA dataset | 97 | 41 | 6 |
| Night drill (21:30 to 00:20) | Simulated text frames | 14 | 7 | 8 |

## 2. Feature spec

**Value to a property owner.** A docked drone can record hours of video every day, and nobody has time to watch it. AeroWatch turns that video into a short account of the day, interrupts the owner only when something matters, and lets them find any moment later.

**Key requirements**

1. **Log with context.** Record people, vehicles and activity with place and time, and connect them to earlier sightings, such as a vehicle returning for a second visit.
2. **Alert as it happens.** Raise security and safety alerts from configurable rules while frames arrive. Each alert carries its evidence and a recommended action.
3. **Make footage searchable.** Index every frame so it can be found by object, time or zone, and answer follow-up questions from that index.

## 3. Architecture

![AeroWatch architecture](images/architecture.png)

*Figure 2. System architecture, from drone footage to the dashboard.*

The main design decision is to **separate perception from analysis**. Detection takes about 4 seconds per 4K frame on a CPU, while analysing all 97 frames takes under 20 milliseconds. Perception writes a list of observations once, and the analyst only reads observations. This has three benefits:

- Rules can be changed and the whole day replayed instantly.
- Real footage and simulated text frames go through the same analyst.
- The deployed app needs no GPU or model weights.

### 3.1 Perception

1. **Sample.** 33 keyframes, roughly a minute apart, are read from 10 MEVA clips.
2. **Detect.** An aerial YOLO model finds people and vehicles. A general YOLO model adds large-vehicle candidates.
3. **Assign zones.** One wide frame covers several parts of the campus. Five zones (academy entrance, main parking, lawn walkway, bus station, access road) are outlined once per flight segment and carried to later frames with a SIFT homography. Each visible zone becomes its own indexed frame.
4. **Link tracks.** Vehicles that stay in the same place across frames become one track.
5. **Review.** A vision-language model (VLM) checks one crop per uncertain track.
6. **Describe.** The VLM adds attributes for every track and writes an analysis of every frame.

![Campus zones](images/zones.jpg)

*Figure 3. Campus zones outlined on three reference views.*

### 3.2 Memory across the day

For each incoming frame the analyst updates three kinds of state:

- **Occupancy per zone**, used for notes such as "Since the last look 58 seconds earlier: 7 people (was 3)."
- **Presence spans**, which record how long people or vehicles have been in a zone. Loitering rules depend on these.
- **Visit history** for distinctive vehicles (trucks, vans, buses, motorcycles, machinery), including sightings in other zones.

![Ingest flow](images/ingest-flow.png)

*Figure 4. What happens when one observation arrives.*

### 3.3 Alerting

Thirteen rules live in a JSON file, so a site operator can change them without touching code.

| Rule type | Example | Severity |
| --- | --- | --- |
| Presence | 3 or more people standing on the access road | Medium |
| Dwell | A person stays 60 seconds in one zone between 22:00 and 06:00 | High |
| Repeat visit | A truck or van returns to the same zone | Medium |
| Keyword | The description mentions smoke or a person lying on the ground | High |
| Telemetry | Altitude below 15 m, or battery below 20% | High / Medium |

A rule waits 30 minutes before firing again in the same zone. Alerts are deterministic, which keeps them fast, testable and explainable. Language models are used where language helps: reviewing detections, describing scenes, summarising and answering questions.

![Alert evaluation flow](images/alert-flow.png)

*Figure 5. How each alert rule is evaluated.*

### 3.4 Indexing

SQLite holds tables for frames, detections, events, alerts and vehicle visits, with indexes on time, zone and object type.

- **Structured search** comes first. All terms must match the same object, so "red truck" will not match a frame with a red car and a blue truck. Attributes such as "sedan", "walking" and "backpack" are searchable too.
- **Full-text search** (FTS5) over descriptions is the fallback for other keywords.
- Time ranges can cross midnight.

![Database schema](images/schema.png)

*Figure 6. Main tables of the frame index. Every table also has a scenario column.*

### 3.5 Question answering

![Question answering flow](images/qa-agent.png)

*Figure 7. The agent plans lookups, runs them and writes an answer from the results.*

The model chooses up to three of seven tools: event search, frame search, alerts, vehicle history, object statistics, zone report and timeline. Counts come from the database, and the answer is written from the tool results. Recent chat is passed along so follow-up questions work. Zone and time filters are kept only when the question names them. A visit is one trip: sightings of the same vehicle within 40 minutes count once, even if it moved between zones.

## 4. Data and assumptions

The first prototype used unrelated stock clips. They could not support the core idea of the project, because a vehicle seen in one clip could never return in another. I asked for one property with several locations, and the following datasets were compared.

| Dataset | Outcome |
| --- | --- |
| **MEVA UAV** | **Chosen.** One campus, people and varied vehicles, real morning and evening timestamps, CC BY 4.0. |
| VisDrone MOT | Mostly unrelated city streets, non-commercial licence. |
| AU-AIR | Real telemetry, but a road junction with few people. |
| Zenodo 15862267 | One parking area, cars only, 44 GB. |
| UAVDT, Songdo | Roads only. |
| Okutama-Action | People only. |

The MEVA archive is about 26 GB. Only the needed keyframes and short excerpts were fetched, using HTTP range requests.

| Item | Assumption |
| --- | --- |
| Images and timestamps | Real, recorded on 7 March 2018. Zone views from the same keyframe are spaced 5 seconds apart to imitate a camera pan. |
| Zones | Outlined by hand. |
| Altitude, battery, map position | Simulated. MEVA publishes no drone telemetry. |
| Closing time | 17:00, assumed for the demo and editable. |
| Vehicle make and model | A visual estimate by the VLM. |
| Night drill | Fully simulated, including its written assessments. MEVA has no night drone footage. |

## 5. Tool choices

| Need | Choice | Reason |
| --- | --- | --- |
| Find and count objects | YOLO11s trained on VisDrone | Alerts need counts and positions. CLIP or BLIP alone would describe a whole image without locating each person. |
| Review and describe | Gemini 3.5 Flash Lite | Returns structured JSON, accepts several images in one request and has a free tier. |
| Questions | GPT-OSS 20B on Groq | Fast responses on a free tier. Each provider backs up the other. |
| Agent design | Plain Python with a fixed tool set | Seven tools did not justify a framework such as LangChain, and every step is easy to inspect and test. |
| Storage | SQLite with FTS5 | No server to run, and the schema maps directly to Postgres. |
| Interface | FastAPI and React | Replaced an early Streamlit version to get proper pages and smoother replay. |
| Hosting | Vercel | Static media on a CDN and the API as a serverless function. |

![Deployment](images/deployment.png)

*Figure 8. Deployment on Vercel.*

## 6. Experiments

### 6.1 General detector or aerial detector

Both detectors ran on the same 33 keyframes at confidence 0.35 or higher. The VisDrone model used 1920 px input and the COCO model 1280 px.

![Detector comparison](images/detectors.jpg)

*Figure 9. Raw detections overall, and on one crop of the same frame.*

The general model missed most people, so the aerial model became the primary detector. The comparison includes the difference in input size. The COCO model is kept only to propose large vehicles, and those proposals must pass review.

### 6.2 A VLM as a second opinion

Both detectors confused similar classes. A coach bus was labelled a truck and a boom lift was labelled a truck. Sending every detection to a VLM would be too expensive, so only uncertain tracks are reviewed, 12 crops per request, and the verdict applies to the whole track.

Of **50 tracks reviewed in 5 requests, 24 were kept, 17 relabelled and 9 rejected.** For example, a "truck" became a boom lift and a "bus" that was really a mobile home was removed.

![VLM review outcomes](images/review.jpg)

*Figure 10. Results of the VLM review, with examples.*

### 6.3 From "car" and "person" to useful descriptions

The early dashboard said little more than "1 car at the academy entrance", and only the busiest view of each zone was captioned. I asked for detail closer to the examples in the brief. The changes:

- **Attributes per track.** All 532 tracks were described from crops of the original 4K image, 20 per request (27 requests). Vehicles get body style, likely make and visible features. People get clothing, carried items and pose. The prompt forbids guessing age, gender, ethnicity or identity.
- **Scenes in sequence.** Up to three consecutive views of a zone go in one request (41 requests for 97 frames), so the model can say what changed.
- **Grounding.** The area outside the zone is darkened and detector counts are included in the prompt. Before this, captions began with "An aerial view shows" and described things outside the zone.
- **Cleanup.** Prompt artefacts such as "subject 3" leaked into the text and are rewritten in plain language.

![Object attributes](images/attributes.jpg)

*Figure 11. Attributes generated for individual tracks.*

![Before and after descriptions](images/before-after.jpg)

*Figure 12. The same frame described before and after these changes.*

### 6.4 Can a VLM name the make of a vehicle?

Only partly. The same parked truck was called a Ram 1500 in one flight and a Chevrolet Silverado in another. Makes are therefore kept only for larger crops, shown as estimates, and **never used to decide identity**. Matching across the day uses colour and type. 105 of 997 vehicle detections carry a make.

### 6.5 Less memory gave better memory

The first version followed every car by colour. It produced 74 events, including a parked truck that supposedly made four visits. Four changes fixed most of this:

- Follow only distinctive vehicles individually.
- Assume a parked vehicle stayed through a gap in coverage.
- Ignore an absence seen from a different viewpoint.
- Tolerate one missed detection.

The log fell from 74 to 30 events. Adding activity events later brought it to 41.

![Effect of memory changes](images/memory.png)

*Figure 13. Effect of the memory changes on the event log.*

### 6.6 Video summaries grounded in motion

Free-form VLM summaries of clips were vague: "A drone captures an aerial view of a campus entrance and parking lot over several seconds." Each of the 11 clips is now tracked every 1.5 seconds. Camera drift is removed, and a vehicle counts as moving only if its original spot is empty. The one-sentence summary is built from those measurements.

![Video tracking](images/tracking.jpg)

*Figure 14. A tracked car in the 11:06 clip and the summary built from measured movement.*

## 7. Results

### Patrol overview

![Patrol timeline](images/timeline.png)

*Figure 15. Frames and alerts per zone. Larger dots mean more people. There is no footage between 11:18 and 16:56.*

![Objects found](images/objects.png)

*Figure 16. Objects found in the recorded patrol.*

### Frame description

![Frame detail](images/frame-detail.jpg)

*Figure 17. An indexed frame with its description, context and assessment.*

### Logs

![Linked bus sightings](images/bus-context.jpg)

*Figure 18. The analyst links two sightings of the same bus across zones.*

The same logic handles return visits: "Blue Ford F150 spotted at bus station, 23:54. This is its second visit today (last seen 21:32)." *(drill)*

### Alerts and recommendations

![Alerts from the recorded patrol](images/alerts.jpg)

*Figure 19. Alerts from the recorded patrol. The access-road alert covers the five people standing there at 11:06.*

![Night drill timeline](images/drill.png)

*Figure 20. Alerts and telemetry across the 14 frames of the night drill. Red is high severity and orange is medium. Frames are evenly spaced on the axis.*

| Drill alert | Evidence | Recommendation |
| --- | --- | --- |
| Person in a dark hoodie loitering at academy entrance, 00:01. | Present for 60 seconds in 3 frames. | Send a guard and keep the drone on the person until they are identified. |
| Possible fire at main parking, 00:12. | Description mentions smoke. | Call the fire service now and keep the drone at a safe distance upwind. |

### Search

| Query | Frames | Events |
| --- | --- | --- |
| "show all truck events" | 19 | 4 |
| "truck" after 16:00 | 4 | 1 |
| "red sedan" | 29 | 2 |
| "backpack" | 8 | 3 |

### Summary and follow-up questions

> During the patrol, five people were spotted on the access road at 11:06, people lingered at the academy entrance after closing at 17:02, and a black Chevrolet Tahoe was seen waiting in the drop-off loop at 10:44.

![Assistant conversation](images/assistant.jpg)

*Figure 21. A question and its follow-up in the night drill.*

**Q (night drill):** How many times did the blue truck come?  
**A:** The blue Ford F150 made 2 visits: one at 21:32, and a second from 23:50 to 23:54.

**Q (recorded patrol):** Which alert matters most and what should I do?  
**A:** The 17:02 alert for five people lingering at the academy entrance after closing. Verify with the front desk whether late visitors are expected. *(shortened)*

## 8. Testing

All **32 automated tests** pass: 26 for analyst behaviour and 6 for the API.

| Area | What is checked |
| --- | --- |
| Logging | A truck is logged with place and time. Consecutive sightings count as one visit. |
| Memory | A returning truck is recognised. One missed detection does not end a visit, two do. Changing the estimated make does not split a history. |
| Alerts | Loitering fires at 00:01. The same behaviour in daytime raises nothing. A 20-minute gap is not loitering. Cooldowns hold. People walking past on the access road do not raise the road alert. |
| Emergencies | Smoke, low altitude and low battery each raise an alert. |
| Search and Q&A | Object, attribute, time and zone queries. Both the model path and the offline path. A zone the question never named is dropped. A truck that changes zone on the same trip still counts as one visit. |
| API | Replay matches the stored index, custom frames work, invalid input is rejected. |

**Dynamic inputs**, tried through the custom-frame feature after the recorded patrol:

| Input | Result |
| --- | --- |
| "A person in a red jacket waiting by the doors", entrance, 23:30, stays 2 min | Night presence alert at 23:30, then loitering at 23:31 |
| "Smoke rising from a white van", parking, 17:40, battery 15% | Possible fire and low battery alerts |
| "A person lying on the ground", walkway, 17:40 | Possible emergency alert |
| Raise the gathering threshold from 7 to 9 | Alerts drop from 6 to 3 |
| Move closing time from 17:00 to 18:00 | Alerts drop from 6 to 5 |

![Threshold sensitivity](images/sensitivity.png)

*Figure 22. How the total number of alerts changes with two rule thresholds.*

## 9. Scalability

On a laptop CPU, analysing 97 frames takes about 17 ms and an indexed search about 2 ms. Perception is the bottleneck.

![Cost comparison](images/cost.png)

*Figure 23. Savings from batching VLM calls, and the gap between detection and analysis time.*

![Proposed scaled architecture](images/scaling.png)

*Figure 24. Proposed architecture for many sites.*

- **Partition by site.** Analyst state belongs to one site, so sites can be spread across workers behind a queue.
- **Sample adaptively.** Skip frames without motion and sample faster after an alert.
- **Spend VLM calls per track.** Describing 1,192 detections one by one would take 1,192 calls. Grouping into 532 tracks and batching 20 at a time needs 27. A fixed site could also reuse descriptions of vehicles that have not moved since the last flight.
- **Alert first, describe later.** In production, rule alerts should fire on detections immediately and VLM descriptions should follow asynchronously.
- **Storage.** Move to Postgres with the same indexes, keep media in object storage, and expire old visits from memory.

## 10. How I used AI tools

I built AeroWatch in Cursor with an AI coding agent. The agent wrote the code, proposed the architecture and drafted this report. My part was setting constraints, reviewing each version and deciding what had to change.

| Stage | What I asked for | What the agent did |
| --- | --- | --- |
| Understanding | A simple explanation of the brief, a dataset and a build plan | Explained the task and suggested an approach |
| Constraints | English output, free-tier Groq or Gemini, public data | Built a first prototype on stock clips |
| Data | Rejected the mismatched clips and asked for one place with several locations, people, cars and trucks | Compared datasets and moved to MEVA |
| Core build | Detection and the rest of the project | Wrote the pipeline, memory, rules, index, agent and tests |
| Interface | Replace Streamlit with a multi-page React dashboard | Added FastAPI and the React app |
| Quality | Videos and images visible, and detailed descriptions like the brief's examples | Added video clips, object attributes and per-frame analysis |
| Deployment | Push to GitHub and deploy on Vercel | Configured and deployed the app |

## 11. Limitations and next steps

**Limitations**

- MEVA drone footage has no labels, so detections were checked by eye and no precision or recall is reported.
- Look-alike vehicles merge. Black pickups seen in parking and at the entrance at the same time share a single history.
- The VLM sometimes disagrees with the detector. At 17:23 the caption says six people and the detector found seven.
- Perception runs offline, and scene descriptions can draw on up to two later frames in the same batch.
- Night and emergency behaviour has only been tried on simulated frames, and the text parser is simple.

**Next steps**

1. Label a few hundred frames and measure detection and alert accuracy.
2. Use appearance embeddings to tell similar vehicles apart.
3. Sample more densely and add a multi-object tracker for moving people.
4. Project zones from a map using real GPS and gimbal data.
5. Learn each site's normal activity and alert on deviations.

# AeroWatch demo video script

Target length: about 7 minutes. Roughly 5.5 minutes of demo and 1.5 minutes on process.

Lines in *italics* are actions. Everything else is spoken.

## Before recording

- Open https://aerowatch-eosin.vercel.app in a full-size browser window, on **Recorded patrol**.
- Close `.env` and `.env.local` in the editor. They contain secrets.
- Keep these ready in the editor: your first chat prompt, `data/rules.json`, and a terminal in `D:\AeroWatch`.
- Rehearse the Assistant questions once. The wording of answers changes each time.

---

## Part 1: Demo

### 0:00 Introduction
*Overview page.*

Hi, I'm Ifrah, and this is AeroWatch, a security analyst for a docked drone.

A drone can record hours of video every day, but a property owner can't watch all of it. AeroWatch watches for them. It remembers what happened during the day, raises alerts when something needs attention, and keeps every frame searchable.

*Point at the sentence under "Overview".*

At the top is a one-sentence AI summary of the whole patrol. Below it are the real footage and the alerts that matter most.

### 0:30 Video processing
*Open Videos. Select the 16:59 clip, "White Prevost H3-45 bus on the move". Tick Zones.*

This is real drone footage of one campus from the public MEVA dataset. The campus is split into five zones, like the entrance, the parking lot and the bus station.

*Click the bus in the moving objects list.*

The system tracks objects through the clip and removes camera drift, so it can tell a moving bus from parked cars. The summary under the video is built from that measured movement. My first attempt let the model write freely, and it only said things like "a drone captures an aerial view".

### 1:10 Detection pipeline
*Open Detection.*

Here is how frames are analysed. The first experiment compared two detectors. A general YOLO model found 30 people across these frames. A model trained on drone footage found 325.

*Scroll to "Review of uncertain tracks".*

Even that model mixed up similar vehicles. So uncertain detections go to a vision-language model, twelve at a time. Out of fifty, it relabelled seventeen and rejected nine. This "truck", for example, is actually a boom lift.

### 1:45 Frame search and descriptions
*Open Frames. Click the Truck chip.*

Every frame is stored in a SQLite index. Searching for "truck" returns nineteen frames.

*Set From to 16:00.*

Adding a time filter narrows that to four. You can also search by details like "red sedan" or "backpack".

*Click Clear, then the Bus chip, then "17:00 Bus station".*

Each frame has a description of what is happening. Under "Context from earlier", the analyst compares it with the previous check and remembers that this bus was on the access road a minute before.

*Click an object in the list.*

Every object has a close-up, what it's doing and where. Vehicle makes are only estimates from this height, so they're used for display. The system matches vehicles by colour and type.

### 2:35 Alerts
*Open Alerts. Select "People lingering at academy entrance after closing, 17:02."*

Alerts come from thirteen rules. I kept them deterministic so they're fast and easy to explain. Each alert shows the evidence, here people present for two minutes after closing, and a recommended action: check with the front desk whether late visitors are expected.

### 3:00 Memory across the night
*Switch to "Night drill (simulated)" at the top. Open Live replay, set speed to 0.5× and click Play. Pause around frame 7.*

The dataset has no night footage, so this drill uses simulated text frames on the same campus. The analyst reads them one at a time, the way a live feed would arrive.

A blue Ford F150 visits the bus station at 9:32. When it comes back at 11:54, the analyst remembers the earlier visit and flags it as a second visit.

*Click Next until frame 10.*

At midnight a person appears at the entrance. The first alert is medium priority. After a minute, it escalates to loitering.

*Click End.*

Later the same engine catches smoke in the parking lot, and uses telemetry to warn about low altitude and low battery.

### 3:50 Dynamic input and tuning
*Scroll to "Send a custom frame". Enter:*
- *What the drone sees:* `A person lying on the ground`
- *Zone:* Lawn walkway
- *Stays (min):* `0`
*Click Send frame.*

You can test your own scenarios too. If I describe a person lying on the ground, it immediately raises an emergency alert and tells the owner to send a guard.

*Open Rules. Turn off the "Fire or smoke" switch.*

Rules are configurable. Turning one off or changing a threshold replays the whole patrol and shows the effect straight away.

*Click Reset.*

### 4:20 Follow-up questions
*Open Assistant. Click "How many times did the blue truck come?"*

The assistant answers questions about the patrol. A language model picks up to three lookup tools, the database does the counting, and the answer is written from those results. The blue truck came twice. The 23:50 sighting on the access road and the 23:54 sighting at the bus station are the same visit.

*Ask:* `What alerts did that truck trigger and what action is recommended?`

It also handles follow-ups. I don't have to name the truck again. The tools it used and the related frames are shown under each answer.

### 4:55 Scaling
*Show the scaling diagram from the report, or stay on the dashboard.*

The key design choice was separating perception from analysis. Detection is slow, but analysing the full patrol takes under twenty milliseconds. To scale, I'd split sites across workers behind a queue, skip frames with no motion, and only call the vision model for new or unusual objects. Batching by track already cut about twelve hundred possible calls down to twenty-seven.

---

## Part 2: Process

### 5:30 How I worked
*Switch to the editor and show your first prompt.*

I built this with an AI coding agent in Cursor. My first prompt was simply the assignment and a request to explain, in plain language, what to build and which dataset to use.

I set the constraints early: free-tier Groq and Gemini, and public data.

*Scroll through the later prompts.*

The first version used unrelated stock clips. That didn't work, because a vehicle in one clip could never come back in another. So I asked for a single property with several locations, and we moved to MEVA.

Later I replaced the Streamlit interface with React. Then I noticed the output only said "car" or "person", so I gave the agent the brief again and asked for detailed descriptions.

*Open `data/rules.json`, then run `python -m pytest -q` in the terminal.*

The agent wrote the code, the rules and the tests. My job was to review each version and push on what was missing. All thirty-two tests pass.

### 6:35 Close
*Back to Overview.*

With more time, I'd label some footage to measure accuracy and use visual embeddings to tell similar vehicles apart. Thanks for watching.

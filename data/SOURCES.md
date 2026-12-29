# Data sources

## Footage

Multiview Extended Video with Activities (MEVA), UAV drop 01, by Kitware Inc. and IARPA.
Licensed under [CC BY 4.0](https://mevadata.org/resources/MEVA-data-license.txt). https://mevadata.org/

The footage was recorded by DJI Inspire 1 drones over the Muscatatuck Urban Training Center in Indiana.
This project uses 33 keyframes from ten clips recorded on 7 March 2018, between 10:42 and 17:34.
The exact clips and offsets are in `patrol.json`.

Changes made: single keyframes were extracted, cropped to zones, resized and re-encoded. Eleven excerpts of 8 to 14 seconds were cut and re-encoded at 720p. Five views were blurred and darkened as backdrops for the drill.

## What is real and what is simulated

| Field | Origin |
| --- | --- |
| Images and timestamps | Real. Each zone view is offset by 5 seconds to mimic the camera panning. |
| Zone names and outlines | Drawn by hand on one reference frame per flight. |
| Altitude, battery, map position | Simulated. MEVA publishes no drone telemetry. |
| Closing time (17:00) | Assumed for the demo. Editable in `rules.json`. |
| Vehicle make and model | Visual estimate by the vision model. Often a guess from this altitude. |
| Night drill | Fully simulated text frames in `simulation.json`, drawn over a blurred daytime view. |

## Models

- `dronefreak/visdrone-yolo11s` (AGPL-3.0), trained on VisDrone.
- Ultralytics `yolov8s` (AGPL-3.0), trained on COCO.
- Gemini 3.5 Flash Lite for image review and captions, GPT-OSS 20B on Groq for text.

## Why MEVA

| Dataset | One site | People | Vehicles | Verdict |
| --- | --- | --- | --- | --- |
| MEVA UAV | Yes, a campus with parking, entrance and bus station | Yes | Cars, vans, pickups, buses | Chosen. Real timestamps, morning and evening flights, CC BY 4.0. |
| VisDrone MOT | No, mostly unrelated city streets | Yes | Yes | Has ground-truth tracks, but no single property. Non-commercial licence. |
| AU-AIR | One intersection | Few | Yes | Real telemetry, but a road junction and not a property. |
| Zenodo 15862267 | One parking area | Yes | Cars only | 44 GB and no other vehicle types. |
| UAVDT, Songdo | Roads | No | Yes | Vehicles only. |
| Okutama-Action | One field | Yes | No | People only. |
| Stock clips (Pexels) | No | Yes | Yes | Used in the first version. The scenes did not match. |

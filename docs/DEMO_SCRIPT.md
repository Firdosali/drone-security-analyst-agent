# Demo Script (5–7 minutes)

Narration is written to be read aloud. Timings are targets, not hard limits.
Everything shown is live data produced by the running system.

## Before you start (not counted in the 7 minutes)

1. PostgreSQL container running, API on `127.0.0.1:8000`, Vite on `127.0.0.1:5173`.
2. Sidebar shows **LINK STABLE**.
3. Have a short clip ready (≤10 s). `scripts/make_test_video.py` generates one.
4. Keep the provider on **Demo (simulated)** unless you deliberately want the real
   model — Florence-2 takes ~9 s per frame on this CPU and will exceed the
   recording window.

---

## 0:00 — 0:40 · Introduce the system

> "This is the Drone Security Analyst. It takes recorded drone footage, samples
> it into frames, runs a vision model over those frames, and turns what it sees
> into structured security events and explainable alerts. Everything lands in
> PostgreSQL, and an analyst agent answers questions about the stored records —
> with citations."

Point at the sidebar: **Operations, Video Intelligence, Security Events, Alert
Console, Drone Telemetry, AI Analyst**.

> "One thing to state up front: this is a local, single-operator prototype. There
> is no authentication, and it is designed to run on loopback only."

**Show:** the footer line *"Simulated observations are always labelled"*.

## 0:40 — 1:20 · Open the operations dashboard

Click **Operations**.

> "Every number here comes from the API — there are no hardcoded metrics. Right
> now: patrols ingested, detected events, open alerts, high-priority alerts, and
> which drones reported telemetry in the last 15 minutes. Below that, a 24-hour
> event timeline, the alert severity split, object categories, and the open
> high-priority queue."

**Show:** hover the event timeline; point at "Window start" and the bucket size so
the time window is explicit.

## 1:20 — 2:10 · Upload a drone video

Click **Video Intelligence**.

> "Upload is synchronous: the same request extracts frames, runs the provider,
> generates events and raises alerts. I'll keep demo mode so this runs in about a
> tenth of a second."

Set **Vision provider** = `Demo (simulated)`, **Scene label** = `main gate`,
**Drone ID** = `SIM-DRONE-01`, **Frame interval** = `1`, **Max frames** = `8`.
Drop the clip, click **Upload & analyze**.

> "The result card reports frames, events and alerts, and — importantly — the
> observation mode. It says SIMULATED, because no model was involved in this run."

**Show:** the returned summary and the SIMULATED badge.

## 2:10 — 2:50 · Frame extraction and observations

Click **Open investigation** (or the patrol row).

> "Eight frames were sampled at one-second intervals. The Frames tab shows the
> actual JPEGs the pipeline wrote, each with its timestamp."

Click **Frames**. Open one frame.

> "Behind each frame there are observations: an object category, the raw model
> label, a bounding box when the provider gives one, and the video timestamp.
> Florence-2's detector does not return per-object confidence, so confidence is
> stored as null rather than invented."

## 2:50 — 3:30 · Investigate a detected person or vehicle

Click the **Event timeline** tab, then an event.

> "This is a person detected at video time 5 seconds, frame 5, at the scene label
> 'main gate'. The drawer shows the stored frame, the raw attributes, and any
> alert that this event produced."

Click through to the linked alert.

> "Notice the description begins with '[simulated]'. That prefix is written at the
> data layer, so it cannot be lost in the UI."

## 3:30 — 4:10 · Show a generated security alert

Click **Alert Console**.

> "Alerts come from three deterministic rules, not from a model's opinion: person
> in a restricted zone, vehicle in a restricted zone, and possible loitering —
> which means a person category persisted across three consecutive sampled frames.
> Every message names the rule, the zone, the video time and the frame."

**Show:** a HIGH `RESTRICTED_ZONE_PERSON` alert, then the MEDIUM `LOITERING_PERSON`
one.

> "Loitering here means repeated visible presence. It is not a claim about intent,
> and the text says so."

## 4:10 — 4:40 · Acknowledge the alert

Open the alert, click **Acknowledge**.

> "Acknowledgement records operator triage. It does not delete the alert or change
> the event — the evidence stays. Watch the counters: open goes down,
> acknowledged goes up."

**Show:** the open/acknowledged stat change and the success notice.

## 4:40 — 5:10 · Show telemetry

Click **Drone Telemetry**.

> "These are stored flight samples, not generated positions: battery, altitude,
> ground speed, heading, flight/GPS/camera status, plus battery and altitude
> charts and the recorded GPS route. The route is a schematic plot of stored
> coordinates — there is no basemap and no georeferencing."

**Show:** the "Simulated telemetry" notice and the sample count.

## 5:10 — 5:50 · Ask the AI analyst

Click **AI Analyst**. Ask: **"Summarize today's patrol."**

> "The agent parses the question, picks from a fixed set of read-only tools, and
> builds the answer from stored rows. Every claim carries a record id and a
> timestamp. It cannot run SQL, shell or Python."

**Show:** the answer, the "VIDEO SUMMARY" and "DETERMINISTIC TEMPLATE" tags, and the
supporting-records cards.

> "The tag says deterministic template because Ollama isn't running on this
> machine. The system discloses that instead of pretending a language model wrote
> it."

## 5:50 — 6:20 · Follow-up question

Ask: **"Which vehicles were detected?"**

> "Same conversation, same patrol. The follow-up stays scoped to this video,
> because the conversation stores the last video id. Let me open the session
> detail — four messages, two turns, persisted in PostgreSQL."

## 6:20 — 6:50 · Supporting timestamps and evidence

Open the evidence drawer / **Security Events**, filter by object `person`.

> "Every layer is auditable: event ids, frame numbers, video timestamps, the
> provider that produced them, and the rule that fired. If a claim can't be traced
> to a row, the agent says the records don't exist rather than guessing."

## 6:50 — 7:00 · Limitations and next steps

> "What this is not: no authentication or RBAC, no identity recognition, no
> georeferencing, synchronous processing, and semantic frame search is scaffolding
> because no embedding model runs yet. The honest next steps are a GPU-backed
> inference queue, real aerial evaluation data, authentication, and wired-up
> embeddings."

---

## If something goes wrong

| Symptom | Say this | Fix |
| --- | --- | --- |
| Sidebar shows link down | "The API isn't running; I'll restart it." | Start uvicorn, refresh |
| Upload returns 422 | "That clip wasn't decodable — I'll use the generated test clip." | `scripts/make_test_video.py` |
| Upload takes minutes | "That's Florence-2 on CPU." | Switch provider to Demo |
| Chat answers are terse | "That's the deterministic template; Ollama isn't running." | Expected — explain, don't hide |
| No alerts after a real-model run | "The model only detected an object category no rule covers." | Use demo mode for the alert segment |

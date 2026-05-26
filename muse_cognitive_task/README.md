# Muse Cognitive Task Battery

A Pygame-based EEG cognitive task suite that presents a resting baseline, an N-Back task, and a Reaction Time task while emitting timestamped LSL event markers for synchronisation with a Muse S EEG stream.

---

## Session overview

The app runs a fixed, non-skippable sequence:

```
Metadata entry → Baseline (questionnaire + 2-min eyes-closed) → N-Back → Reaction Time → End screen
```

Each phase transition and every stimulus event is broadcast as a string marker on an LSL outlet. A separate Python script (to be built) subscribes to both the marker stream and the Muse EEG stream and records them together to XDF.

---

## Verifying the marker stream (development only)

To confirm the outlet is working without running a full session, use the two test scripts together:

**Terminal 2 first:**
```bash
python3 tests/test_lsl_subscriber.py
```

**Terminal 1:**
```bash
python3 tests/test_lsl_markers.py
```

`test_lsl_markers.py` creates the outlet, waits for you to press Enter, then pushes all 19 defined markers once. The subscriber terminal should print each marker with its LSL timestamp as it arrives. All 19 should appear in order.

---

## Two-terminal setup

Open two terminal tabs before starting a session.

### Terminal 1 — LSL subscriber (start first)

Resolves the marker stream and prints every marker as it arrives. Start this before the task app so no early markers are missed.

```bash
cd ~/Desktop/Muse/muse_cognitive_task
python3 tests/test_markers.py
```

Leave it running for the entire session. Press `Ctrl-C` after the session ends.

### Terminal 2 — Task app (start last)

```bash
cd ~/Desktop/Muse/muse_cognitive_task
python3 main.py
```

The app creates its LSL marker outlet on launch. Once you see `[LSL] Marker stream created` in this terminal, the subscriber in Terminal 1 will resolve it automatically.

---

## Session data output

Each session writes two files to `muse_cognitive_task/data/`:

| File | Contents |
|------|----------|
| `YYYY-MM-DDTHH-MM-SS_session.json` | Session metadata, questionnaire covariates, N-Back summary (seed, accuracy, hit/miss counts), RT summary (mean, std, per-trial list, false start count) |
| `YYYY-MM-DDTHH-MM-SS_trials.json` | Per-trial records for both N-Back and Reaction Time phases |

Pressing `Escape` at any point triggers a clean early exit — partial data is always written.

---

## config.py flags

| Flag | Default | Description |
|------|---------|-------------|
| `SCREEN_WIDTH` / `SCREEN_HEIGHT` | `1440` / `900` | Display resolution. Match your monitor. |
| `FULLSCREEN` | `False` | Set to `True` for real EEG sessions. Eliminates window manager interference (NFR-2). |
| `DEBUG` | `True` | Prints the full N-Back stimulus sequence with target positions to Terminal 3 at task start, and an RT summary table at the end of the RT task. Set to `False` for real sessions. |
| `NBACK_LEVEL` | `2` | N-Back level (2 = 2-back). Increase for harder variants. |
| `NBACK_TRIALS` | `60` | Total N-Back trials. Minimum 30 for clean EEG epoch averaging. |
| `NBACK_SEED` | `None` | Random seed for N-Back sequence generation. `None` = fresh random seed each session (seed is saved in the JSON). Set to a specific integer to replay an identical sequence — useful for debugging. |
| `NBACK_STIMULUS_DURATION_MS` | `500` | Stimulus on-time per N-Back trial. |
| `NBACK_ISI_MS` | `2000` | Blank inter-stimulus interval per N-Back trial. |
| `RT_TRIALS` | `40` | Number of Reaction Time trials. |
| `RT_FOREPERIOD_MIN_MS` / `RT_FOREPERIOD_MAX_MS` | `1500` / `3500` | Uniform random foreperiod range. Jitter is critical for clean EEG — do not reduce the range. |
| `BASELINE_DURATION_SECONDS` | `120` | Eyes-closed resting baseline duration. An audible beep signals the end. |
| `SAMPLE_RATE` | `256` | Muse S hardware sample rate. Not used by the task app directly — included for reference by the XDF recorder script. |

### Recommended settings for real sessions

```python
FULLSCREEN = True
DEBUG      = False
```

Everything else can stay at its default for a standard 2-back protocol.

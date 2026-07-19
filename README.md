# Muse Cognitive EEG — Longitudinal Monitoring System

A personal neuroscience project for weekly cognitive and mental health monitoring using the Muse S EEG headband, Python analysis pipeline, PostgreSQL database, and Apache Superset visualization.

---

## Pre-Session Checklist

Before starting any session, confirm the following:

- **Charge the Muse S overnight** — always start with a full charge. Low battery (below 50%) is the primary cause of Bluetooth dropout mid-session, which loses the RT phase data. Plug in the night before every session.
- **Turn off Bluetooth on nearby phones** — if your Muse is paired to an iPhone or Android device in the same room, it will auto-connect and block your Mac from subscribing to the EEG stream.
- **Activate the correct Python environment** — this project requires Python 3.11. See Environment Troubleshooting below.

---

## Weekly Session Protocol

Follow these steps in order every session. If you have missed several weeks, simply resume — the system is designed for longitudinal data and will pick up where it left off.

### Step 1: Connect Muse S to Laptop via Bluetooth

1. Put on the Muse S headband and turn it on
2. Enable Bluetooth on your MacBook Air
3. Open a Terminal window and activate the muse venv:
   ```bash
   source ~/venvs/muse/bin/activate
   ```
4. Run:
   ```bash
   python3 -m muselsl list
   ```
   This scans for nearby Muse devices and returns the device address.

5. Connect to the device using the address returned above:
   ```bash
   python3 -m muselsl stream --address <YOUR_MUSE_ADDRESS>
   ```
   Leave this terminal running. It maintains the Bluetooth connection and streams EEG data. You should see `{"rc":0}` in the output — this is a success message.

6. Open a second Terminal window, activate the venv, and run:
   ```bash
   source ~/venvs/muse/bin/activate
   python3 -m muselsl view --version 2
   ```
   This opens a real-time EEG visualization window. Confirm you can see four channels of oscillating signal before proceeding. Close this window when ready to begin the session.

### Step 2: Start the Task Presentation App

1. Open a new Terminal window and activate the venv:
   ```bash
   source ~/venvs/muse/bin/activate
   ```
2. Navigate to the task app folder:
   ```bash
   cd muse_cognitive_task
   ```
3. Launch the app:
   ```bash
   python3 main.py
   ```
4. The app will open in a window and present the baseline questionnaire. Answer all questions honestly — they are stored as covariates and used to explain session-to-session variability in your EEG metrics.

   Do not proceed past the questionnaire yet — start the LSL recorder first (Step 3), then return to the app.

### Step 3: Start the LSL Recorder

1. Open a new Terminal window (you should now have three running) and activate the venv:
   ```bash
   source ~/venvs/muse/bin/activate
   ```
2. Navigate to the main project folder:
   ```bash
   cd Muse
   ```
3. Start the recorder:
   ```bash
   python3 lsl_recording.py
   ```
   The recorder will confirm it has connected to both the EEG stream and the marker stream before proceeding. If either stream is not found, check that Steps 1 and 2 are both running correctly.

4. Once the recorder confirms both streams are connected, return to the Task Presentation App and proceed through the session.

### Step 4: Run the Session

The Task Presentation App runs the following sequence automatically:

- **Baseline questionnaire** — covariates collection
- **2-minute eyes-closed baseline** — sit still, eyes fully closed, relax
- **N-Back task** — 60 trials of 2-back working memory test
- **Reaction time task** — 40 trials of simple reaction time

When the session ends, the app will display a summary screen. Press spacebar to exit.

Stop the LSL recorder by pressing **Ctrl+C** in Terminal 3. It will print a recording summary and write the session files.

### Step 5: Run the Analysis Pipeline

1. Locate the output files from the session:
   - XDF file: `/data/session_<TIMESTAMP>.xdf`
   - Session JSON: `/muse_cognitive_task/data/<TIMESTAMP>_session.json`
   - Trials JSON: `/muse_cognitive_task/data/<TIMESTAMP>_trials.json`

2. Open `analysis_pipeline.py` and update the three filename constants at the top of the file:
   ```python
   xdf_filename     = "session_2026-05-17T09-45-28.xdf"
   session_filename = "2026-05-17T09-45-05_session.json"
   trials_filename  = "2026-05-17T09-45-05_trials.json"
   ```

3. Run the pipeline:
   ```bash
   python3 analysis_pipeline.py
   ```
   The pipeline will preprocess the EEG, compute all metrics, and write an analyzed JSON file to `/data/analyzed/`.

   If the Muse dropped mid-session, run the pipeline anyway. It handles partial sessions gracefully — baseline and N-back metrics will be computed if those phases completed, and RT metrics will be null if the RT phase was cut short.

### Step 6: Load Data and View Dashboard

1. Start the Docker containers if not already running:
   ```bash
   docker-compose up -d
   ```

2. Load the new session into the database:
   ```bash
   python3 db_init.py
   ```
   The script will print `LOADED` for new sessions and `SKIPPED` for sessions already in the database. It is safe to run multiple times.

   To overwrite a session you have already loaded (e.g. after rerunning the pipeline with a fix):
   ```bash
   python3 db_init.py --file data/analyzed/<TIMESTAMP>_analyzed.json --overwrite
   ```

3. Open Superset in your browser:
   ```
   http://localhost:8088
   Username: admin
   Password: admin
   ```

4. Navigate to your dashboard: **Muse Cognitive EEG — Longitudinal Monitoring**. Charts will update automatically with the new session data.

---

## File Structure

```
project/
├── analysis_pipeline.py          # EEG analysis — update filenames before each run
├── lsl_recording.py              # Records EEG + marker streams to XDF
├── xdf_writer.py                 # XDF file format writer (dependency of lsl_recording.py)
├── db_init.py                    # Loads analyzed JSONs into PostgreSQL
├── docker-compose.yml            # PostgreSQL + Superset containers
├── Dockerfile.superset           # Custom Superset image with psycopg2
├── docker/
│   └── requirements-local.txt
├── muse-env-requirements-311.txt # Python 3.11 venv requirements (use this)
├── muse-env-requirements.txt     # Python 3.12 requirements (do not use)
├── data/
│   ├── *.xdf                     # Raw session recordings (can delete after analysis)
│   └── analyzed/
│       └── *_analyzed.json       # Permanent session metrics — never delete
└── muse_cognitive_task/
    ├── main.py                   # Task app entry point
    ├── config.py                 # Timing, display, and feature flags
    ├── baseline.py               # Eyes-closed baseline phase
    ├── nback.py                  # N-back working memory task
    ├── reaction_time.py          # Simple reaction time task
    ├── lsl_markers.py            # LSL marker stream management
    ├── session_log.py            # Session and trial JSON writer
    └── data/
        ├── *_session.json        # Session metadata and covariates
        └── *_trials.json         # Per-trial behavioral data
```

---

## Configuration

Key flags in `muse_cognitive_task/config.py`:

| Flag | Default | Description |
|---|---|---|
| `FULLSCREEN` | `False` | Set to `True` for real sessions |
| `DEBUG` | `False` | Set to `True` to print N-back sequence in terminal |
| `NBACK_LEVEL` | `2` | N-back difficulty (2 recommended) |
| `NBACK_TRIALS` | `60` | Number of N-back trials per session |
| `RT_TRIALS` | `40` | Number of reaction time trials per session |
| `BASELINE_DURATION_SECONDS` | `120` | Eyes-closed baseline duration |

Key flag in `lsl_recording.py`:

| Flag | Default | Description |
|---|---|---|
| `XDF` | `True` | `True` = write XDF file, `False` = write CSV files |

The channel quality thresholds in `check_channel_quality()` in `analysis_pipeline.py` can be adjusted per channel if a specific electrode shows systematic false flags. Current thresholds:

| Threshold | Value | Meaning |
|---|---|---|
| `gamma_rel >` | `0.15` | Flags likely muscle artifact |
| `beta_rel >` | `0.35` | Flags likely muscle or contact artifact |
| `alpha_rel <` | `0.08` | Flags likely DC drift or poor contact |

---

## Environment Troubleshooting

### Python Version

**This project requires Python 3.11.** Do not use Python 3.12 — muselsl 2.5.0 is incompatible with Python 3.12's asyncio event loop changes, causing a `Characteristic notifications already started` error on every stream attempt.

To create the correct environment from scratch:

```bash
# Install Python 3.11 via Homebrew if not already present
brew install python@3.11

# Create the venv with Python 3.11 explicitly
python3.11 -m venv ~/venvs/muse

# Activate
source ~/venvs/muse/bin/activate

# Install bleak FIRST at the pinned version before other packages upgrade it
pip install bleak==0.21.1

# Install all other dependencies
pip install -r muse-env-requirements-311.txt
```

Use `muse-env-requirements-311.txt` — not `muse-env-requirements.txt`. The latter contains Python 3.12-specific package versions (numpy 2.5.1) that are incompatible with Python 3.11.

### Bluetooth Connection Issues

If `muselsl stream` fails, try these steps in order:

1. **Another process holds the connection:**
   ```bash
   pkill -f muselsl
   ```
   Wait 5 seconds, retry.

2. **Muse firmware stuck in connected state:**
   Hold the Muse button for 10 seconds until it powers off. Wait 30 seconds. Power back on. Retry immediately.

3. **macOS cached BLE state:**
   System Settings → Bluetooth → turn off → wait 10 seconds → turn on. Run `muselsl stream` immediately before any other app connects.

4. **Phone auto-connecting:**
   Turn off Bluetooth on all nearby phones and tablets that have the Muse paired.

5. **Persistent failure after all of the above:**
   Restart your Mac. After login, go straight to Terminal without opening other apps. Power cycle the Muse. Toggle Mac Bluetooth off and on. Then immediately run `muselsl stream`.

### Muse Battery

Always charge overnight. The Muse S does not display a meaningful low battery warning until it is critically low. A session started at 30% battery may drop mid-session around the 290-second mark, cutting off the RT phase. Check that the LED is showing a strong green before starting.

### XDF Dropout Recovery

If the Muse drops mid-session, run `analysis_pipeline.py` anyway. The pipeline handles partial sessions gracefully:

- If baseline and N-back completed before the dropout, those metrics will be computed normally
- RT metrics will be null and stored as null in the database
- Load the partial session with `db_init.py` as normal
- Note the dropout in the session's mood/stress context when reviewing Superset

---

## Dashboard Charts — What Each One Tells You

### Session Log Table

A factual record of every session showing duration, artifact rate, and when it was analyzed. This is a quality control chart, not a clinical one.

**What to watch:** Artifact rates above 20% signal a hardware or protocol issue — sessions with high artifact rates should be discounted when interpreting EEG metrics. Very short session durations (under 300 seconds) indicate the Muse connection dropped before the RT phase. Always check this chart first before drawing conclusions from the others.

---

### N-Back Accuracy Trend

Your percentage of correct responses (hits + correct rejections) across the 60-trial N-back task. This is the most direct behavioral measure of working memory performance.

**What to watch:** A stable line in the 80-95% range is healthy. A gradual downward trend over months is the most important warning sign in the dashboard — it is one of the earliest behavioral markers of cognitive decline. Week-to-week fluctuations of ±10% are normal and usually explained by sleep or stress covariates. It is the 6-month and 12-month trajectory that matters, not individual sessions.

---

### N-Back d-Prime Trend

D-prime is a signal detection theory metric combining hit rate and false alarm rate into a single sensitivity score. It is more rigorous than raw accuracy because it accounts for response bias — you could achieve 90% accuracy by never pressing the button, but d-prime would expose that strategy.

**What to watch:** D-prime above 2.0 reflects strong working memory discrimination. Below 1.0 suggests difficulty distinguishing targets from non-targets. Track this alongside accuracy — if accuracy holds steady but d-prime drops, you are maintaining performance by becoming more conservative in your responses. This is a subtle but meaningful cognitive shift worth noting.

---

### Reaction Time Trend

Mean and standard deviation of your simple reaction time across 40 trials. Two separate signals are visible in this chart.

**What to watch:** Mean RT reflects processing speed — expect your personal baseline to fall between 250-350ms. Standard deviation (variability) is arguably more sensitive than mean for detecting early cognitive changes. Increased variability before mean RT changes is a well-documented early marker. If you observe stable mean RT alongside climbing standard deviation over several months, that pattern warrants attention. A mean RT consistently above 400ms or trending upward over 6+ months is also worth noting.

---

### N-Back Response Breakdown

A stacked bar showing hits, misses, false alarms, and correct rejections per session. This provides the components underlying your accuracy and d-prime scores.

**What to watch:** False alarms (pressing when you should not) versus misses (not pressing when you should) tell different cognitive stories. Increasing false alarms suggest reduced inhibitory control or impulsivity. Increasing misses suggest declining working memory capacity or attentional lapses. This chart tells you which mechanism is driving any accuracy changes visible in the accuracy trend.

---

### Alpha ERD Trend

Alpha event-related desynchronization — the percentage change in alpha power when your brain engages with the N-back task compared to the pre-stimulus baseline. Values should be **negative**, reflecting alpha suppression during cognitive engagement.

**What to watch:** Values in the -20% to -50% range indicate healthy neural engagement. Values trending toward zero or turning positive over time suggest the brain is less efficiently suppressing alpha during cognitive demand — an early signal of reduced neural efficiency. This is one of the most sensitive EEG markers available in this system, but it requires clean data to be trustworthy. Always cross-reference with the artifact rate in the Session Log before drawing conclusions. Positive values in this chart almost always indicate a data quality problem rather than a genuine cognitive finding. TP9 and TP10 (temporal channels) are your most reliable ERD channels — weight them more heavily than AF7 and AF8 which are closer to facial muscles.

---

### P300 Latency Trend

The time in milliseconds between stimulus onset and the peak P300 voltage deflection in the averaged ERP. P300 latency reflects the speed of cognitive evaluation — how quickly your brain classifies a stimulus as a target requiring a response.

**What to watch:** Your personal baseline will establish itself over the first 5-10 sessions. A gradual increase in latency over months — even 20-30ms — is clinically meaningful. P300 latency slowing is one of the most replicated EEG findings in aging and early cognitive decline research. With only 15-20 target epochs per session, individual P300 estimates are noisy — focus on the trend across sessions rather than any single data point. Sessions with fewer than 15 kept epochs should be treated as unreliable for P300.

---

### Frontal Alpha Asymmetry (FAA) Trend

The log-transformed difference in alpha power between right (AF8) and left (AF7) frontal channels. Positive values indicate left-hemisphere dominance associated with approach motivation and positive affect. Negative values indicate right-hemisphere dominance associated with withdrawal motivation and depression risk.

**What to watch:** Your personal baseline matters more than population norms. If your FAA is consistently around +0.2 and drops to -0.5 over several consecutive sessions, that shift is meaningful regardless of the absolute values. Sustained negative FAA across multiple sessions — especially correlated with low mood ratings in your covariates — is worth taking seriously as a mental health signal. This chart serves as your EEG-based mood monitor over time. Note that FAA is unreliable when AF8 is flagged by the channel quality check — check the Session Log for AF8 quality before interpreting FAA values.

---

### Theta/Beta Ratio Trend

Frontal theta power divided by frontal beta power, measured during the resting baseline. Elevated theta/beta ratio has been associated with attentional difficulties, cognitive fatigue, and in sustained elevation, with depression and anxiety.

**What to watch:** Your personal baseline range will emerge over the first few months of data. Values consistently above 3.0-4.0 warrant attention, particularly if correlated with high stress ratings or low mood scores in your covariates. Week-to-week fluctuation is normal and expected. A sustained upward trend across 2-3 months is the signal to watch for rather than individual high values.

---

### Baseline Alpha by Channel

A bar chart showing relative alpha power for each of the four channels (TP9, AF7, AF8, TP10) during the eyes-closed resting baseline. This is a cross-sectional quality check for each session rather than a longitudinal trend.

**What to watch:** TP9 and TP10 (temporal channels) should show higher alpha than AF7 and AF8 (frontal channels) — alpha is naturally stronger in posterior regions during rest. Large asymmetry between left and right channels on the same side (TP9 vs TP10, or AF7 vs AF8) is worth noting as a potential signal or artifact issue. Most importantly, alpha_rel should be your dominant band at 0.30-0.55 on temporal channels. If it is consistently low (below 0.15) on temporal channels, check that your eyes were fully closed during the baseline, that the headband fit was snug, and that you minimized movement and jaw tension during the 2-minute recording. If AF8 shows delta_rel above 0.50, the right frontal electrode has lifted — reseat the headband and rerun the session.

---

## Tips for Clean Data

- **Charge the Muse S overnight before every session** — always start at 100%. Low battery causes mid-session dropout that cuts off the RT phase
- **Test 90 minutes after waking** — sleep inertia suppresses alpha and inflates delta in the first 30-60 minutes post-waking; natural cortisol peaks provide alertness before caffeine is needed
- **Morning sessions only** — morning testing (before noon) produces significantly lower artifact rates than evening sessions due to eye fatigue and increased blink rate later in the day. Standardize on morning testing
- **Check AF8 electrode contact specifically** — the right frontal electrode is prone to lifting if the headband is not firmly seated on the right side. Apply a small amount of water to the AF8 contact area before putting on the headband
- **Maintain consistent caffeine protocol** — caffeine suppresses resting alpha by approximately 30% and affects behavioral metrics. Either always test caffeinated or always test without; log it accurately every session regardless
- **Log your sleep hours honestly** — sleep quality is the strongest predictor of session-to-session EEG variability
- **Sit completely still during N-back** — jaw clenching and head movement create broadband artifact that contaminates ERD measurements. Take three slow deep breaths and consciously relax your jaw before the N-back begins
- **Hold blinks to the inter-stimulus interval** — blinking during letter presentation creates frontal artifact that survives ICA and inflates post-stimulus alpha power, keeping ERD positive
- **Eyes fully closed during baseline** — even brief eye opening collapses alpha power and invalidates the baseline metrics

---

## Longitudinal Interpretation Notes

Individual sessions are noisy. Patterns across 10+ sessions become meaningful. Patterns across 50+ sessions are genuinely informative.

The most powerful analysis available after accumulating sessions is correlating your covariate data (sleep, mood, stress, caffeine) with your EEG and behavioral metrics. The Session Master View SQL query in Superset joins all tables and enables this analysis directly in the dashboard.

If you observe any of the following patterns sustained across 3 or more consecutive sessions, consider sharing your dataset with a neurologist or neuropsychologist:

- N-back accuracy declining below 70% consistently
- P300 latency increasing by more than 50ms from your personal baseline
- Reaction time variability doubling from your personal baseline
- FAA consistently negative alongside low self-reported mood scores
- Alpha ERD consistently near zero or positive with low artifact rates on TP9 and TP10

Starting this longitudinal record at age 47 with a family history of dementia is a scientifically meaningful decision. The research literature shows that subtle EEG and behavioral changes can precede clinical symptoms by years. This system gives you the earliest possible personal window into those changes.

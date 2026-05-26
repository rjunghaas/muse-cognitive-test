"""
test_lsl_markers.py — Publisher side of the marker stream validation.

Run this in Terminal 1 AFTER starting test_lsl_subscriber.py in Terminal 2.
Pushes every defined marker once with a short gap between each, then exits.

Usage:
    python test_lsl_markers.py
"""

import time
from lsl_markers import create_marker_stream, Markers

outlet = create_marker_stream()
print("Outlet live. Start test_lsl_subscriber.py in another terminal, then press Enter.")
input()

TEST_MARKERS = [
    Markers.SESSION_START,
    Markers.phase_transition("BASELINE"),
    Markers.BASELINE_START,
    Markers.BASELINE_END,
    Markers.phase_transition("NBACK"),
    Markers.NBACK_START,
    Markers.NBACK_STIMULUS_NONTARGET,
    Markers.NBACK_STIMULUS_TARGET,
    Markers.NBACK_RESPONSE_CORRECT,
    Markers.NBACK_RESPONSE_INCORRECT,
    Markers.NBACK_MISS,
    Markers.NBACK_END,
    Markers.phase_transition("RT"),
    Markers.RT_START,
    Markers.RT_FOREPERIOD_START,
    Markers.RT_STIMULUS_ON,
    Markers.RT_RESPONSE,
    Markers.RT_END,
    Markers.phase_transition("DONE"),
    Markers.SESSION_END,
]

for marker in TEST_MARKERS:
    ts = outlet.push(marker)
    print(f"  pushed  {marker:<40}  ts={ts:.6f}")
    time.sleep(0.1)

outlet.close()
print("\nAll markers pushed. Check subscriber terminal for received output.")

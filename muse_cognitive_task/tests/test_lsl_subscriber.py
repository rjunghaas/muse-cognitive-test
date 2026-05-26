"""
test_lsl_subscriber.py — Subscriber side of the marker stream validation.

Resolves the CognitiveTaskMarkers stream and prints each marker as it arrives.
Runs until Ctrl+C.

Start this BEFORE running test_lsl_markers.py in the other terminal.

Usage:
    python test_lsl_subscriber.py
"""

from pylsl import StreamInlet, resolve_byprop

print("Resolving CognitiveTaskMarkers stream (waiting up to 10 s)...")
streams = resolve_byprop("name", "CognitiveTaskMarkers", minimum=1, timeout=10.0)
if not streams:
    raise RuntimeError("Stream not found. Is test_lsl_markers.py running?")

inlet = StreamInlet(streams[0])
info = inlet.info()
print(f"Connected: '{info.name()}' | type={info.type()} | source_id={info.source_id()}")
print("Listening for markers — press Ctrl+C to stop.\n")

count = 0
try:
    while True:
        sample, ts = inlet.pull_sample()
        count += 1
        print(f"  [{count:>3}]  {ts:.6f}  {sample[0]}")
except KeyboardInterrupt:
    print(f"\nStopped. {count} marker(s) received.")

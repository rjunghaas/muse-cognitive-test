import pylsl
import numpy as np

print("Looking for marker stream...")
streams = pylsl.resolve_byprop('type', 'Markers', timeout=5)
if not streams:
    print("ERROR: No marker stream found. Start main.py first.")
    exit(1)

inlet = pylsl.StreamInlet(streams[0])
print("Connected. Listening...\n")

stimulus_timestamps = []
all_markers = []

try:
    while True:
        sample, timestamp = inlet.pull_sample()
        marker = sample[0]
        all_markers.append((timestamp, marker))
        print(f"{timestamp:.3f}  {marker}")

        if marker.startswith('NBACK_STIMULUS'):
            stimulus_timestamps.append(timestamp)

        if marker == 'NBACK_END':
            print("\n--- N-Back Summary ---")
            if len(stimulus_timestamps) > 1:
                intervals = np.diff(stimulus_timestamps)
                print(f"Stimulus intervals: mean={np.mean(intervals):.3f}s  "
                      f"std={np.std(intervals):.4f}s  "
                      f"min={np.min(intervals):.3f}s  "
                      f"max={np.max(intervals):.3f}s")
                print(f"Expected: mean≈2.500s, std<0.010s")

            targets = sum(1 for _, m in all_markers
                         if m == 'NBACK_STIMULUS:TARGET')
            nontargets = sum(1 for _, m in all_markers
                            if m == 'NBACK_STIMULUS:NONTARGET')
            total = targets + nontargets
            if total > 0:
                print(f"Target ratio: {targets}/{total} "
                      f"= {targets/total*100:.1f}% (expected 25-33%)")

        if marker == 'RT_END':
            rt_timestamps = [(t, m) for t, m in all_markers
                     if m == 'RT_STIMULUS_ON']
            response_timestamps = [(t, m) for t, m in all_markers
                          if m == 'RT_RESPONSE']
            print("\n--- Reaction Time Summary ---")
            if len(rt_timestamps) == len(response_timestamps):
                rts = [(r[0] - s[0]) * 1000 for s, r in
                    zip(rt_timestamps, response_timestamps)]
                print(f"Trials completed: {len(rts)}")
                print(f"Mean RT: {np.mean(rts):.1f}ms")
                print(f"Std RT:  {np.std(rts):.1f}ms")
                print(f"Min RT:  {np.min(rts):.1f}ms")
                print(f"Max RT:  {np.max(rts):.1f}ms")
                print(f"Expected: mean 150-400ms, std <100ms")
            else:
                print("WARNING: Stimulus and response counts don't match")

except KeyboardInterrupt:
    print("\nStopped.")
import csv
from datetime import date
import pylsl
import numpy as np
from scipy.signal import welch
from collections import deque
import time
import os

SAMPLE_RATE = 256
BUFFER_SECONDS = 4
BUFFER_SIZE = SAMPLE_RATE * BUFFER_SECONDS
CHANNEL_NAMES = ['TP9', 'AF7', 'AF8', 'TP10']

# Rolling buffer for each channel
buffers = [deque(maxlen=BUFFER_SIZE) for _ in range(4)]

def compute_band_power(data, fs, fmin, fmax):
    freqs, psd = welch(data, fs=fs, nperseg=fs)
    mask = (freqs >= fmin) & (freqs <= fmax)
    return np.trapz(psd[mask], freqs[mask])

def print_dashboard(buffers):
    os.system('clear')
    print("=" * 60)
    print("  MUSE EEG LIVE MONITOR")
    print("=" * 60)
    
    for i, (name, buf) in enumerate(zip(CHANNEL_NAMES, buffers)):
        if len(buf) < SAMPLE_RATE * 2:
            print(f"  {name}: collecting data...")
            continue
            
        data = np.array(buf)
        theta = compute_band_power(data, SAMPLE_RATE, 4, 8)
        alpha = compute_band_power(data, SAMPLE_RATE, 8, 12)
        beta  = compute_band_power(data, SAMPLE_RATE, 13, 30)
        total = compute_band_power(data, SAMPLE_RATE, 1, 40)
        
        print(f"\n  {name}:")
        print(f"    Theta (4-8 Hz):  {theta/total*100:5.1f}%  {'█' * int(theta/total*50)}")
        print(f"    Alpha (8-12Hz):  {alpha/total*100:5.1f}%  {'█' * int(alpha/total*50)}")
        print(f"    Beta (13-30Hz):  {beta/total*100:5.1f}%  {'█' * int(beta/total*50)}")
    
    print("\n" + "=" * 60)
    print("  Ctrl+C to stop")

# Resolve an EEG stream on the network
#print('Looking for EEG stream...')
streams = pylsl.resolve_byprop('type', 'EEG', timeout=5)
inlet = pylsl.StreamInlet(streams[0])
print("Connected.  Building buffer...")

'''if not streams:
    print("No EEG stream found. Make sure muselsl is streaming.")
else:
    inlet = pylsl.StreamInlet(streams[0])
    info = inlet.info()
    print(f"Stream: {info.name()}, {info.channel_count()} channels @ {info.nominal_srate()} Hz")

# Pull and print samples in a loop
print("\nStreaming data (Ctrl+C to stop):")
print("TP9\t\tAF7\t\tAF8\t\tTP10\t\tAUX")
print("-" * 70)'''

'''try:
    while True:
        # pull_chunk gets multiple samples at once (more efficient than pull_sample)
        samples, timestamps = inlet.pull_chunk(timeout=1.0, max_samples=10)
        if samples:
            for sample, ts in zip(samples, timestamps):
                # Print each channel value formatted to 2 decimal places
                formatted = "\t\t".join(f"{v:8.2f}" for v in sample)
                print(f"{formatted}  | t={ts:.3f}")
except KeyboardInterrupt:
    print("\nStopped.")'''

last_update = time.time()
try:
    while True:
        samples, _ = inlet.pull_chunk(timeout=0.1, max_samples=32)
        for sample in samples:
            for i in range(4):
                buffers[i].append(sample[i])
        
        if time.time() - last_update > 1.0:  # update display every second
            if len(buffers[0]) >= SAMPLE_RATE * 2:
                print_dashboard(buffers)
            last_update = time.time()

except KeyboardInterrupt:
    print("\nMonitor stopped.")
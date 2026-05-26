import pyxdf
import os

FILENAME = './data/session_2026-05-10T18-44-48.xdf'
print(f"XDF file size: {os.path.getsize(FILENAME)} bytes")

# Read and print first few bytes to verify magic number
with open(FILENAME, 'rb') as f:
    magic = f.read(4)
    print(f"Magic bytes: {magic}")  # should print b'XDF:'

streams, header = pyxdf.load_xdf(FILENAME)
for stream in streams:
    name = stream['info']['name'][0]
    n_samples = len(stream['time_stamps'])
    first_ts = stream['time_stamps'][0]
    last_ts = stream['time_stamps'][-1]
    print(f"{name}: {n_samples} samples, "
          f"ts range {first_ts:.3f} - {last_ts:.3f}")
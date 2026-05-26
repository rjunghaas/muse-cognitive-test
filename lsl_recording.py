import csv
import json
import pylsl
import datetime
from xdf_writer import XDFWriter
import os

XDF = True
DEBUG_PRINT_SAMPLES = False
eeg_inlet = None
markers_inlet = None

def run_recording_loop(eeg_inlet, markers_inlet, eeg_writer, marker_writer, eeg_file, markers_file, writer, eeg_stream_id, marker_stream_id, epoch_to_lsl_offset, recording_start_time):
    eeg_samples_count = 0
    marker_count = 0
    last_status_time = datetime.datetime.now()

    try:
        while True:
            eeg_samples, eeg_timestamps = eeg_inlet.pull_chunk(timeout=0.0, max_samples=32)
            if eeg_samples:
                if XDF:
                    corrected = [ts + epoch_to_lsl_offset for ts in eeg_timestamps]
                    writer.write_samples(eeg_stream_id, corrected, eeg_samples)
                    eeg_samples_count += len(eeg_samples)
                else:
                    for sample, ts in zip(eeg_samples, eeg_timestamps):
                        if DEBUG_PRINT_SAMPLES:
                            formatted = "\t\t".join(f"{v:8.2f}" for v in sample)
                            print(f"{formatted} | t={ts:.3f}")
                        eeg_writer.writerow([ts + epoch_to_lsl_offset] + list(sample))
                        eeg_samples_count += 1
            
            if not XDF and eeg_samples_count > 0 and eeg_samples_count % 2560 == 0:
                eeg_file.flush()
                markers_file.flush()

            marker_sample, marker_ts = markers_inlet.pull_sample(timeout=0.0)
            if marker_sample:
                if XDF:
                    writer.write_samples(marker_stream_id, [marker_ts], [marker_sample])
                else:
                    marker_writer.writerow([marker_ts, marker_sample[0]])
                marker_count += 1
                print(f"MARKER: {marker_ts:.3f} {marker_sample[0]}")

            now = datetime.datetime.now()
            if(now - last_status_time).seconds >= 10:
                elapsed = (now - datetime.datetime.strptime(recording_start_time, "%Y-%m-%dT%H:%M:%S")).seconds
                print(f"[Status] {elapsed}s elapsed | " f"EEG samples: {eeg_samples_count} |" f"Markers: {marker_count}")
                last_status_time = now
    
    except KeyboardInterrupt:
        pass
    
    return eeg_samples_count, marker_count


# 1. Resolve EEG stream (type = 'EEG'), fail clearly if not found
session_id = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
safe_id = session_id.replace(":", "-")
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')
os.makedirs(DATA_DIR, exist_ok=True)

eeg_stream = pylsl.resolve_byprop('type', 'EEG', timeout=5)
if not eeg_stream:
    print("No EEG stream found.  Make sure muselsl is streaming.")
    exit(1)
else:
    eeg_inlet = pylsl.StreamInlet(eeg_stream[0], processing_flags=pylsl.proc_clocksync)
    eeg_info = eeg_inlet.info()
    print(f"Stream: {eeg_info.name()}, {eeg_info.channel_count()} channels @ {eeg_info.nominal_srate()} Hz")

# 2. Resolve Markers stream (type = 'Markers'), fail clearly if not found
# 4. Create two separate inlets
markers_stream = pylsl.resolve_byprop('type', 'Markers', timeout=5)
if not markers_stream:
    print("No Markers stream found.  Make sure muse_cognitive_task app is running.")
    exit(1)
else:
    markers_inlet = pylsl.StreamInlet(markers_stream[0], processing_flags=pylsl.proc_clocksync)
    markers_info = markers_inlet.info()
    print(f"Stream: {markers_info.name()}, {markers_info.channel_count()} channels @ {markers_info.nominal_srate()} Hz")

# Adjust time on EEG stream to LSL time so that both streams have same timestamps
lsl_now = pylsl.local_clock()
epoch_now = datetime.datetime.now().timestamp()
epoch_to_lsl_offset = lsl_now - epoch_now

# 3. Confirm both streams found before proceeding
print("Both inlets exist.  Proceeding...")
recording_start_time = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

# Initialize the XDF writer if boolean set to true
if XDF:
    xdf_filename = os.path.join(DATA_DIR, "session_" + safe_id + ".xdf")
    writer = XDFWriter(xdf_filename)
    eeg_stream_id = writer.add_stream(
        stream_id = 1,
        name = "Muse S",
        stream_type = "EEG",
        channel_count = 5,
        nominal_srate = 256.0,
        channel_format = "float32",
        source_id = "muse_s_eeg"
    )
    marker_stream_id = writer.add_stream(
        stream_id = 2,
        name = "muse_cognitive_task_v1",
        stream_type = "Markers",
        channel_count = 1,
        nominal_srate = 0.0,
        channel_format = "string",
        source_id = "muse_cognitive_task_v1"
    )

# 5. Pull from both inlets in a loop, writing rows with timestamps
# 8. Filename includes session timestamp for uniqueness
eeg_filename = os.path.join(DATA_DIR, "session_" + safe_id + "_eeg.csv")
markers_filename = os.path.join(DATA_DIR, "session_" + safe_id + "_markers.csv")
manifest_filename = os.path.join(DATA_DIR, safe_id + "_manifest.json")
eeg_samples_count = 0
marker_count = 0

if XDF:
    eeg_samples_count, marker_count = run_recording_loop(eeg_inlet, markers_inlet, None, None, None, None, writer, eeg_stream_id, marker_stream_id, epoch_to_lsl_offset, recording_start_time)
else:
    with open(eeg_filename, 'w', newline='') as eeg_file, open(markers_filename, 'w', newline='') as markers_file:
        # 6. Write EEG to CSV:  timestamp + 5 channel columns
        eeg_writer = csv.writer(eeg_file, delimiter=',')
        marker_writer = csv.writer(markers_file)
        eeg_writer.writerow(['timestamp', 'TP9', 'AF7', 'AF8', 'TP10', 'AUX'])
        marker_writer.writerow(['timestamp', 'marker'])
        eeg_samples_count, marker_count = run_recording_loop(eeg_inlet, markers_inlet, eeg_writer, marker_writer, eeg_file, markers_file, None, None, None, epoch_to_lsl_offset, recording_start_time)

# print summary
recording_end_time = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
elapsed = (datetime.datetime.strptime(recording_end_time, "%Y-%m-%dT%H:%M:%S") - datetime.datetime.strptime(recording_start_time, "%Y-%m-%dT%H:%M:%S")).seconds
print(f"\n--- Recording Summary ---")
print(f"Duration:      {elapsed}s")
print(f"EEG samples:   {eeg_samples_count} (expected ~{elapsed * 256})")
print(f"Markers:       {marker_count}")
print(f"EEG file:      {eeg_filename}")
print(f"Markers file:  {markers_filename}")

# Close XDFWriter if XDF=true
if XDF:
    writer.close()
    print(f"XDF file:   {xdf_filename}")
else:
    print(f"EEG file:   {eeg_filename}")
    print(f"Markers file:    {markers_filename}")

# 10. Write recording manifest JSON on exit
data = {
    "session_id": session_id,
    "recording_start": recording_start_time,
    "recording_end": recording_end_time,
    "eeg_stream_name": "Muse S",
    "eeg_samples_recorded": eeg_samples_count,
    "marker_count": marker_count,
    "output_files": [xdf_filename] if XDF else [eeg_filename, markers_filename]
}

with open(manifest_filename, 'w', encoding='utf-8') as f:
    json.dump(data, f, indent=4)
print("\nStopped.")


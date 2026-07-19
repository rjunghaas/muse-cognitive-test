import os
import pyxdf
import json
from pathlib import Path
import mne
import numpy as np
import math
from scipy.signal import welch
from scipy import stats
import datetime

# Handle numpy.int64 type serializations
class NumpyEncoder(json.JSONEncoder):
    """Custom JSON encoder that handles numpy types."""
    def default(self, obj):
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.floating):
            return float(obj)
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        return super().default(obj)

# UPDATE FILENAMES BEFORE EACH RUN
xdf_filename = "session_2026-07-19T08-41-55.xdf"
session_filename = "2026-07-19T08-41-38_session.json"
trials_filename = "2026-07-19T08-41-38_trials.json"

# FILENAME CONSTANTS
XDF_DIR = "./data"
JSON_DIR = "./muse_cognitive_task/data"
full_xdf_path = Path(XDF_DIR) / xdf_filename
full_session_path = Path(JSON_DIR) / session_filename
full_trials_path = Path(JSON_DIR) / trials_filename

bands = {
    'delta': (1,4),
    'theta': (4,8),
    'alpha': (8, 12),
    'beta': (13, 30),
    'gamma': (30,45)
}

# Read XDF File
def load_session(full_xdf_path, full_session_path, full_trials_path):
    # CHANNELS AND SAMPLING RATE
    ch_names = ['TP9', 'AF7', 'AF8', 'TP10']
    ch_types = ['eeg', 'eeg', 'eeg', 'eeg']
    sfreq = 256.0  # Muse S native rate
    info = mne.create_info(ch_names = ch_names, sfreq = sfreq, ch_types = ch_types)

    # EVENT_ID DICTIONARY
    event_id = {
        'BASELINE_START':           1,
        'BASELINE_END':             2,
        'NBACK_START':              3,
        'NBACK_STIMULUS_TARGET':    4,
        'NBACK_STIMULUS_NONTARGET': 5,
        'NBACK_RESPONSE_CORRECT':   6,
        'NBACK_RESPONSE_INCORRECT': 7,
        'NBACK_MISS':               8,
        'NBACK_END':                9,
        'RT_START':                 10,
        'RT_FOREPERIOD_START':      11,
        'RT_STIMULUS_ON':           12,
        'RT_RESPONSE':              13,
        'RT_END':                   14,
    }

    streams, header = pyxdf.load_xdf(full_xdf_path)

    # Identify which stream is EEG and which is Markers
    eeg_stream = next(s for s in streams if s['info']['type'][0] == 'EEG')
    marker_stream = next(s for s in streams if s['info']['type'][0] == 'Markers')

    # EEG Data: pyxdf returns (n_samples, n_channels) - transpose to (n_channels, n_samples)
    eeg_data = eeg_stream['time_series'].T
    eeg_data = eeg_data[:4, :]
    eeg_data = eeg_data / 1e6
    eeg_timestamps = eeg_stream['time_stamps']

    # Marker data
    marker_values = [m[0] for m in marker_stream['time_series']]
    marker_timestamps = marker_stream['time_stamps']

    # Convert marker timestamps to sample indices
    # Find nearest EEG sample for each marker timestamp
    events = []
    for ts, marker_str in zip(marker_timestamps, marker_values):
        if marker_str in event_id:
            sample_idx = np.argmin(np.abs(eeg_timestamps - ts))
            events.append([sample_idx, 0, event_id[marker_str]])
    
    if events:
        events = np.array(events, dtype=int) # shape: (n_events, 3)
    else:
        print("WARNING:  No matching markers found in XDF.  Check marker stream")
        events = np.zeros((0,3), dtype=int)


    # LOAD JSONs
    with open(full_session_path) as f:
        session_data = json.load(f)

    with open(full_trials_path) as f:
        trials_data = json.load(f)

    # Checks to ensure data loaded properly
    print(f"EEG: {eeg_data.shape[1]} samples, {eeg_data.shape[0]} channels")
    print(f"Duration: {eeg_data.shape[1]/sfreq:.1f}s")
    print(f"Markers found: {len(events)}")
    print(f"Marker types: {set(marker_values)}")
    print(f"EEG range (µV): min={eeg_data.min()*1e6:.1f}, max={eeg_data.max()*1e6:.1f}")

    return eeg_data, eeg_timestamps, events, session_data, trials_data, info, event_id

def preprocess(raw, events):
    # Step 1:  Bandpass filter 1-45Hz
    raw.filter(l_freq=1.0, h_freq=45.0, method='iir')

    # Step 2:  Notch filter at 60Hz
    raw.notch_filter(freqs=60.0)

    # Step 3: ICA
    ica = mne.preprocessing.ICA(n_components=4, random_state=42)
    ica.fit(raw)

    # Auto-detect blink components using frontal channels
    raw_eog = raw.copy()
    raw_eog.set_channel_types({'AF7': 'eog'})
    ica.exclude = []
    eog_indices, eog_scores = ica.find_bads_eog(raw_eog, ch_name='AF7')
    ica.exclude = eog_indices
    print(f"ICA components excluded: {eog_indices}")

    raw_clean = ica.apply(raw.copy())
    print(f"ICA explained variance: {ica.get_explained_variance_ratio(raw)}")

    return raw_clean, events

def extract_baseline_window(raw_clean, events, event_id):
    """
        Crop raw_clean to just baseline period using marker sample indices.
        Returns a numpy array of shape (4, n_baseline_samples)
    """
    sfreq = raw_clean.info['sfreq']

    # Find BASELINE_START and BASELINE_END sample indices from events array
    baseline_start_rows = events[events[:,2] == event_id['BASELINE_START']]
    baseline_end_rows = events[events[:, 2] == event_id['BASELINE_END']]

    if len(baseline_start_rows) == 0 or len(baseline_end_rows) == 0:
        print("WARNING:  BASELINE_START or BASELINE_END marker not found")
        return None
    
    start_sample = baseline_start_rows[0,0]
    end_sample = baseline_end_rows[0,0]

    # Convert sample indices to times in seconds
    start_time = start_sample / sfreq
    end_time = end_sample / sfreq

    print(f"Baseline window:  {start_time:.1f}s to {end_time:.1f}s " f"({end_time - start_time:.1f}s duration)")

    # Crop the Raw object and extract numpy data
    raw_baseline = raw_clean.copy().crop(tmin=start_time, tmax=end_time)
    baseline_data, _ = raw_baseline[:] # shape: (4, n_samples), units: Volts

    return baseline_data

def get_band_power(data, fs=256, band=(8,12)):
    nperseg = min(fs * 2, len(data))
    noverlap = nperseg // 2
    freqs, psd = welch(data, fs=fs, nperseg=nperseg, noverlap=noverlap)
    freq_mask = (freqs >= band[0]) & (freqs <= band[1])
    return np.trapezoid(psd[freq_mask], freqs[freq_mask])

def extract_all_bands(ch_data_uv, fs=256):
    total_power = get_band_power(ch_data_uv, fs, (1,45))
    results = {}
    for band_name, band_range in bands.items():
        abs_power = get_band_power(ch_data_uv, fs, band_range)
        results[f'{band_name}_abs'] = abs_power
        results[f'{band_name}_rel'] = abs_power / total_power
    return results

def compute_baseline_band_powers(baseline_data, ch_names, fs=256):
    """
        Run Welch PSD on each channel and extract relative band powers.
        baseline_data shape: (4, n_samples), units: Volts
        Returns dict keyed by channel name
    """
    channel_powers = {}

    for i, ch_name in enumerate(ch_names):
        ch_data = baseline_data[i, :]   # 1D array for this channel
        ch_data_uv = ch_data * 1e6   # convert back to microvolts for Welch
        channel_powers[ch_name] = extract_all_bands(ch_data_uv, fs=fs)

        print(f"{ch_name}: alpha_rel={channel_powers[ch_name]['alpha_rel']:.3f}, "
              f"theta_rel={channel_powers[ch_name]['theta_rel']:.3f}")
        
    return channel_powers

def compute_baseline_composites(channel_powers):
    """
        Compute composite metrics from per-channel band powers.
        FAA uses log-transformed alpha power per convention
    """

    af7 = channel_powers['AF7']
    af8 = channel_powers['AF8']

    # Frontal Alpha Asymmetry (FAA)
    # Positive = left dominant = approach motivation / positive affect
    # Negative = right dominant = withdrawal / depression risk
    faa = math.log(af8['alpha_abs'] + 1e-10) - math.log(af7['alpha_abs'] + 1e-10)

    # Frontal Theta/Beta Ratio (averaged across AF7 and AF8)
    frontal_theta = (af7['theta_abs'] + af8['theta_abs']) / 2
    frontal_beta = (af7['beta_abs'] + af8['beta_abs']) / 2
    theta_beta_ratio = frontal_theta / (frontal_beta + 1e-10)

    # Mean alpha across all channels (cognitive reserve proxy)
    mean_alpha_rel = np.mean([channel_powers[ch]['alpha_rel'] for ch in ['TP9', 'AF7', 'AF8', 'TP10']])

    # Mean theta across all channels
    mean_theta_rel = np.mean([channel_powers[ch]['theta_rel'] for ch in ['TP9', 'AF7', 'AF8', 'TP10']])

    composites = {
        'frontal_alpha_asymmetry': round(faa, 4),
        'frontal_theta_beta_ratio': round(theta_beta_ratio, 4),
        'mean_alpha_rel': round(mean_alpha_rel, 4),
        'mean_theta_rel': round(mean_theta_rel, 4)
    }

    print(f"FAA: {faa:.4f}  (positive=good, negative=depression risk)")
    print(f"Theta/Beta: {theta_beta_ratio:.4f}")

    return composites

def assemble_baseline_metrics(channel_powers, composites, baseline_data, fs=256):
    """ Package baseline metrics into the JSON structure """
    duration_seconds = baseline_data.shape[1] / fs

    # Round all values for clean JSON output
    channels_output = {}
    for ch_name, powers in channel_powers.items():
        channels_output[ch_name] = {k: round(v, 6) for k, v in powers.items()}

    return {
        'duration_seconds': round(duration_seconds, 1),
        'channels': channels_output,
        'composite': composites
    }

def compute_nback_task_window_metrics(raw_clean, events, event_id, ch_names, fs=256):
    """
        Compute frontal theta and theta/alpha ratio across the entire N-back task window.
        Same approach as baseline - Welch on the full task segment, no trial-by-trial epoching.
    """
    sfreq = raw_clean.info['sfreq']

    nback_start_rows = events[events[:,2] == event_id['NBACK_START']]
    nback_end_rows = events[events[:,2] == event_id['NBACK_END']]

    if len(nback_start_rows) == 0 or len(nback_end_rows) == 0:
        print("WARNING: NBACK_START or NBACK_END marker not found")
        return None
    
    start_sample = nback_start_rows[0,0]
    end_sample = nback_end_rows[0,0]
    start_time = start_sample / sfreq
    end_time = end_sample / sfreq

    print(f"N-back task window: {start_time:.1f}s to {end_time:.1f}s "
          f"({end_time - start_time:.1f}s duration)")
    
    raw_nback = raw_clean.copy().crop(tmin=start_time, tmax=end_time)
    nback_data, _ = raw_nback[:] # shape: (4, n_samples), Volts

    # Per-channel band powers (same as baseline)
    channel_powers = {}
    for i, ch_name in enumerate(ch_names):
        ch_data_uv = nback_data[i,:] * 1e6
        channel_powers[ch_name] = extract_all_bands(ch_data_uv, fs=fs)

    # Frontal theta:  average of AF7 and AF8
    frontal_theta_af7 = channel_powers['AF7']['theta_abs']
    frontal_theta_af8 = channel_powers['AF8']['theta_abs']

    # Theta/alpha ratio per frontal channel
    theta_alpha_af7 = (channel_powers['AF7']['theta_abs'] / (channel_powers['AF7']['alpha_abs'] + 1e-10))
    theta_alpha_af8 = (channel_powers['AF8']['theta_abs'] / (channel_powers['AF8']['alpha_abs'] + 1e-10))

    result = {
        'frontal_theta_abs': {
            'AF7': round(frontal_theta_af7, 6),
            'AF8': round(frontal_theta_af8, 6),
        },
        'theta_alpha_ratio': {
            'AF7': round(theta_alpha_af7, 4),
            'AF8': round(theta_alpha_af8, 4),
        }
    }

    print(f"Frontal theta AF7={frontal_theta_af7:.4f}  AF8={frontal_theta_af8:.4f}")
    print(f"Theta/alpha  AF7={theta_alpha_af7:.4f}  AF8={theta_alpha_af8:.4f}")

    return result

def compute_nback_erp_epochs(raw_clean, events, event_id, ch_names):
    """
        Create epochs time-locked to TARGET stimuli for P300 analysis.
        Window:  -200ms to +800ms.  Baseline correction:  -200ms to 0ms
    """
    # MNE epochs to use seconds
    tmin, tmax = -0.2, 0.8
    baseline = (-0.2, 0.0)

    # Filter events to TARGET stimulus only
    target_id = event_id['NBACK_STIMULUS_TARGET']

    epochs = mne.Epochs(
        raw_clean,
        events,
        event_id={'TARGET': target_id},
        tmin=tmin,
        tmax=tmax,
        baseline=baseline,
        reject={'eeg': 200e-6},  # 200 microvolt threshold, data is in Volts
        reject_by_annotation=False,
        event_repeated='drop',
        preload=True,
        verbose=False
    )

    n_total = sum(events[:,2] == target_id)
    n_kept = len(epochs)
    n_rejected = n_total - n_kept
    artifact_rate = (n_rejected / n_total *100) if n_total > 0 else 0.0

    print(f"N-back ERP epochs: {n_kept}/{n_total} kept "
          f"({artifact_rate:.1f}% rejected)")
    
    return epochs, n_total, n_kept, artifact_rate

def compute_p300(epochs, ch_names):
    """
        Average epochs to get ERP, then find P300 peak in 250-600ms window on frontal channels AF7 and AF8.
        Returns latency in ms and amplitude in microvolts
    """
    if len(epochs) == 0:
        print("WARNING: No epochs available for P300 computation")
        return {'latency_ms': None, 'amplitude_uv': None,
                'channels_averaged': ch_names}
    
    # Average across epochs -> ERP
    evoked = epochs.average()

    # Times array in seconds
    times = evoked.times

    # P300 search window:  250ms to 600ms post-stimulus
    p300_mask = (times >= 0.25) & (times <= 0.60)

    # Average AF7 and AF8 for frontal P300
    af7_idx = ch_names.index('AF7')
    af8_idx = ch_names.index('AF8')

    # evoked.data shape: (n_channels, n_times), units: Volts
    frontal_erp = (evoked.data[af7_idx, :] + evoked.data[af8_idx, :]) / 2
    frontal_erp_uv = frontal_erp * 1e6 # convert to microvolts for output

    # Find peak within P300 window
    p300_segment = frontal_erp_uv[p300_mask]
    p300_times = times[p300_mask]
    peak_idx = np.argmax(p300_segment)
    p300_latency_ms = round(p300_times[peak_idx] * 1000, 1)
    p300_amplitude = round(p300_segment[peak_idx], 3)

    print(f"P300: latency={p300_latency_ms}ms  amplitude={p300_amplitude}µV")

    return {
        'latency_ms': p300_latency_ms,
        'amplitude_uv': p300_amplitude,
        'channels_averaged': ['AF7', 'AF8']
    }

def compute_alpha_erd(raw_clean, events, event_id, ch_names, fs=256, channel_quality=None):
    """
    Compute alpha ERD for each channel.
    Epochs: -1000ms to +1500ms around all N-back stimuli (target + nontarget).
    Baseline: -1000ms to -100ms pre-stimulus (900ms window for stable Welch).
    ERD = (task_alpha - baseline_alpha) / baseline_alpha * 100
    Negative values = expected suppression during cognitive engagement.
    """
    tmin, tmax = -1.0, 1.5
    baseline_win = (-1.0, -0.1)  # 900ms pre-stimulus baseline

    # Include both target and non-target stimuli
    stimulus_event_ids = {
        'TARGET':    event_id['NBACK_STIMULUS_TARGET'],
        'NONTARGET': event_id['NBACK_STIMULUS_NONTARGET'],
    }

    epochs = mne.Epochs(
        raw_clean,
        events,
        event_id=stimulus_event_ids,
        tmin=tmin,
        tmax=tmax,
        baseline=None,       # no MNE baseline correction - computed manually
        reject={'eeg': 200e-6},
        event_repeated='drop',
        preload=True,
        verbose=False
    )

    n_total = sum(np.isin(events[:, 2], list(stimulus_event_ids.values())))
    n_kept  = len(epochs)
    artifact_rate = ((n_total - n_kept) / n_total * 100) if n_total > 0 else 0.0

    print(f"Alpha ERD epochs: {n_kept}/{n_total} kept "
          f"({artifact_rate:.1f}% rejected)")

    if n_kept == 0:
        print("WARNING: No epochs available for ERD computation")
        return {ch: None for ch in ch_names}, artifact_rate

    times     = epochs.times
    pre_mask  = (times >= baseline_win[0]) & (times <= baseline_win[1])
    post_mask = (times >= 0.0) & (times <= 1.5)

    erd_results = {}

    for i, ch_name in enumerate(ch_names):
        # Skip channels flagged as poor quality
        if channel_quality and not channel_quality[ch_name]['clean']:
            issues = channel_quality[ch_name]['issues']
            print(f"Alpha ERD {ch_name}: SKIPPED — "
                  f"baseline quality issues: {', '.join(issues)}")
            erd_results[ch_name] = None
            continue

        ch_epochs = epochs.get_data()[:, i, :]
        baseline_powers = []
        task_powers = []

        for epoch in ch_epochs:
            pre_data_uv  = epoch[pre_mask] * 1e6
            post_data_uv = epoch[post_mask] * 1e6
            baseline_powers.append(
                get_band_power(pre_data_uv, fs=fs, band=(8, 12)))
            task_powers.append(
                get_band_power(post_data_uv, fs=fs, band=(8, 12)))

        mean_baseline = np.mean(baseline_powers)
        mean_task     = np.mean(task_powers)

        if mean_baseline < 0.01:
            print(f"WARNING: {ch_name} baseline alpha too low "
                  f"({mean_baseline:.6f} µV²) — setting to None")
            erd_results[ch_name] = None
            continue

        erd_pct = ((mean_task - mean_baseline) / mean_baseline) * 100
        erd_results[ch_name] = round(erd_pct, 2)
        print(f"Alpha ERD {ch_name}: {erd_pct:.1f}%  "
              f"(baseline={mean_baseline:.4f} µV²  "
              f"task={mean_task:.4f} µV²)")

    return erd_results, artifact_rate

def compute_rt_beta_prestimulus(raw_clean, events, event_id, ch_names, fs=256):
    """
        Compute frontal beta power in 1000ms pre-stimulus anticipation window.
        Anchor:  RT_STIMULUS_ON. Window: -1000ms to 0ms
    """
    tmin, tmax = -1.0, 0.0

    epochs = mne.Epochs(
        raw_clean,
        events,
        event_id={'RT_STIMULUS_ON': event_id['RT_STIMULUS_ON']},
        tmin=tmin,
        tmax=tmax,
        baseline=None,
        reject={'eeg': 150e-6},
        event_repeated='drop',
        preload=True,
        verbose=False
    )

    n_total = sum(events[:, 2] == event_id['RT_STIMULUS_ON'])
    n_kept = len(epochs)
    artifact_rate = ((n_total - n_kept) / n_total * 100) if n_total > 0 else 0.0

    print(f"RT beta epochs: {n_kept}/{n_total} kept "
          f"({artifact_rate:.1f}% rejected)")

    if n_kept == 0:
        print("WARNING: No epochs for RT beta computation")
        return {ch: None for ch in ['AF7', 'AF8']}, artifact_rate
    
    beta_results = {}

    for i, ch_name in enumerate(ch_names):
        if ch_name not in['AF7', 'AF8']:
            continue
        
        ch_epochs = epochs.get_data()[:, i, :]   # (n_epochs, n_times)
        beta_powers = []

        for epoch in ch_epochs:
            ch_data_uv = epoch * 1e6
            beta_pow = get_band_power(ch_data_uv, fs=fs, band=(13,30))
            beta_powers.append(beta_pow)

        mean_beta = np.mean(beta_powers)
        beta_results[ch_name] = round(float(mean_beta), 6)
        print(f"RT pre-stimulus beta {ch_name}: {mean_beta:.4f}")

    return beta_results, artifact_rate

def compute_rt_erp_epochs(raw_clean, events, event_id, ch_names):
    """
        Create epochs time-locked to RT stimulus onset for visual ERP analysis.
        Window: -200ms to +600ms.  Baseline: -200ms to 0ms.
    """
    tmin, tmax = -0.2, 0.6
    baseline = (-0.2, 0.0)

    epochs = mne.Epochs(
        raw_clean,
        events,
        event_id={'RT_STIMULUS_ON': event_id['RT_STIMULUS_ON']},
        tmin=tmin,
        tmax=tmax,
        baseline=baseline,
        reject={'eeg': 150e-6},
        event_repeated='drop',
        preload=True,
        verbose=False
    )

    n_total = sum(events[:, 2] == event_id['RT_STIMULUS_ON'])
    n_kept = len(epochs)
    artifact_rate = ((n_total - n_kept) / n_total * 100) if n_total > 0 else 0.0

    print(f"RT ERP epochs: {n_kept}/{n_total} kept "
          f"({artifact_rate:.1f}% rejected)")
    
    return epochs, n_total, n_kept, artifact_rate

def compute_behavioral_metrics(trials_data):
    """
        Extract behavioral metrics from trials.json.
        Computes N-back signal detection metrics and RT statistics
    """
    nback_trials = [t for t in trials_data if t['phase'] == 'nback']
    rt_trials = [t for t in trials_data if t['phase'] == 'rt']

    # N-back counts
    hits = sum(1 for t in nback_trials if t['response'] == 'hit')
    misses = sum(1 for t in nback_trials if t['response'] == 'miss')
    false_alarms = sum(1 for t in nback_trials if t['response'] == 'false_alarm')
    correct_rejections = sum(1 for t in nback_trials if t['response'] == 'correct_rejection')
    total_targets = hits + misses
    total_trials = len(nback_trials)

    accuracy_pct = round((hits + correct_rejections) / total_trials * 100, 2) if total_trials > 0 else 0.0

    # d-prime: signal detection theory measure of sensitivity
    hit_rate = hits / (total_targets + 1e-10)
    fa_rate = false_alarms / (false_alarms + correct_rejections + 1e-10)
    hit_rate = float(np.clip(hit_rate, 0.01, 0.99))
    fa_rate = float(np.clip(fa_rate, 0.01, 0.99))
    d_prime = round(float(stats.norm.ppf(hit_rate) - stats.norm.ppf(fa_rate)), 3)

    # N-back RT:  only hits with rm_ms values
    hit_rts = [t['rt_ms'] for t in nback_trials if t['response'] == 'hit' and t['rt_ms'] is not None]

    nback_behavioral = {
        'total_trials': total_trials,
        'total_targets': total_targets,
        'hits': hits,
        'misses': misses,
        'false_alarms': false_alarms,
        'correct_rejections': correct_rejections,
        'accuracy_pct': accuracy_pct,
        'd_prime': d_prime,
        'mean_rt_ms': round(float(np.mean(hit_rts)), 1) if hit_rts else None,
        'std_rt_ms': round(float(np.std(hit_rts)), 1) if hit_rts else None,
    }

    # RT task stats
    rt_values = [t['rt_ms'] for t in rt_trials if t['responded'] and t['rt_ms'] is not None]
    missed_rt = sum(1 for t in rt_trials if not t['responded'])

    rt_behavioral = {
        'total_trials': len(rt_trials),
        'missed': missed_rt,
        'mean_rt_ms': round(float(np.mean(rt_values)), 1) if rt_values else None,
        'std_rt_ms': round(float(np.std(rt_values)), 1) if rt_values else None,
        'min_rt_ms': round(float(np.min(rt_values)), 1) if rt_values else None,
        'max_rt_ms': round(float(np.max(rt_values)), 1) if rt_values else None,
        'cv_rt': round(float(np.std(rt_values) / np.mean(rt_values)), 4) if rt_values and np.mean(rt_values) > 0 else None,
    }

    print(f"N-back: {hits}/{total_targets} hits, {false_alarms} false alarms, "
          f"accuracy={accuracy_pct}%, d'={d_prime}")
    print(f"RT: mean={rt_behavioral['mean_rt_ms']}ms  "
          f"std={rt_behavioral['std_rt_ms']}ms  "
          f"cv={rt_behavioral['cv_rt']}")
    
    return nback_behavioral, rt_behavioral

def assemble_session_metrics(session_id, pipeline_version, baseline_metrics, nback_task_metrics, p300_metrics, erd_results, nback_erp_total, nback_erp_kept, nback_erp_artifact_rate, erd_artifact_rate, rt_beta_results, rt_erp_total, rt_erp_kept, rt_beta_artifact_rate, rt_erp_artifact_rate, nback_behavioral, rt_behavioral, session_data, eeg_data, sfreq=256):
    """
        Assemble all computed metrics into the final JSON structure
    """
    analyzed_at = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

    # Overall artifact rate across all epoch sets
    total_epochs = nback_erp_total + rt_erp_total
    total_kept = nback_erp_kept + rt_erp_kept
    overall_artifact_rate = round((total_epochs - total_kept) / total_epochs * 100, 1) if total_epochs > 0 else 0.0

    return {
        'session_id':        session_id,
        'analyzed_at':       analyzed_at,
        'pipeline_version':  pipeline_version,

        'data_quality': {
            'eeg_samples_recorded':    int(eeg_data.shape[1]),
            'eeg_duration_seconds':    round(eeg_data.shape[1] / sfreq, 1),
            'nback_erp_epochs_total':  nback_erp_total,
            'nback_erp_epochs_kept':   nback_erp_kept,
            'nback_erp_artifact_rate': round(nback_erp_artifact_rate, 1),
            'erd_artifact_rate':       round(erd_artifact_rate, 1),
            'rt_erp_epochs_total':     rt_erp_total,
            'rt_erp_epochs_kept':      rt_erp_kept,
            'rt_erp_artifact_rate':    round(rt_erp_artifact_rate, 1),
            'rt_beta_artifact_rate':   round(rt_beta_artifact_rate, 1),
            'overall_artifact_rate':   overall_artifact_rate,
            'channel_quality': {
                ch: quality['clean'] 
                for ch, quality in channel_quality.items()
            },
            'channel_quality_notes': {
                ch: quality['issues']
                for ch, quality in channel_quality.items()
                if not quality['clean']
            }
        },

        'baseline': baseline_metrics,

        'nback': {
            'task_window': nback_task_metrics,
            'alpha_erd_pct': {
                ch: round(v, 2) if v is not None else None
                for ch, v in erd_results.items()
            },
            'p300': p300_metrics,
        },

        'reaction_time': {
            'beta_pre_stimulus_abs': rt_beta_results,
        },

        'behavioral': {
            'nback': nback_behavioral,
            'reaction_time': rt_behavioral,
        },

        'covariates': session_data.get('covariates', {}),
    }

def write_analyzed_json(metrics, session_id):
    """
        Write final metrics JSON to /data/analyzed folder.
        Filename includes session_id for uniqueness
    """
    analyzed_dir = Path("./data/analyzed")
    analyzed_dir.mkdir(parents=True, exist_ok=True)

    safe_id = session_id.replace(":", "-")
    output_path = analyzed_dir / f"{safe_id}_analyzed.json"

    with open(output_path, 'w') as f:
        json.dump(metrics, f, indent=2, cls=NumpyEncoder)
    
    print(f"\nMetrics written to: {output_path}")
    return output_path

def check_channel_quality(channel_powers, ch_names):
    """
    Flag channels with anomalous spectral profiles suggesting
    muscle artifact or poor electrode contact.
    Returns dict of channel quality flags.
    """
    quality = {}
    for ch_name in ch_names:
        powers = channel_powers[ch_name]
        issues = []

        if powers['gamma_rel'] > 0.15:
            issues.append(f"high gamma ({powers['gamma_rel']:.3f})")
        if powers['beta_rel'] > 0.35:
            issues.append(f"high beta ({powers['beta_rel']:.3f})")
        if powers['alpha_rel'] < 0.08:
            issues.append(f"low alpha ({powers['alpha_rel']:.3f})")

        quality[ch_name] = {
            'clean': len(issues) == 0,
            'issues': issues
        }

        status = 'CLEAN' if not issues else f"FLAGGED: {', '.join(issues)}"
        print(f"Channel quality {ch_name}: {status}")

    return quality

# Main Function
# Load data
eeg_data, eeg_timestamps, events, session_data, trials_data, info, event_id = load_session(full_xdf_path, full_session_path, full_trials_path)

# Create Raw and Preprocess
raw = mne.io.RawArray(eeg_data, info)
raw_clean, events = preprocess(raw, events)
#print(f"ICA explained variance: {ica.get_explained_variance_ratio(raw)}")

# Baseline metrics
ch_names = ['TP9', 'AF7', 'AF8', 'TP10']
baseline_data = extract_baseline_window(raw_clean, events, event_id)
baseline_metrics = None

if baseline_data is not None:
    channel_powers = compute_baseline_band_powers(baseline_data, ch_names)
    channel_quality = check_channel_quality(channel_powers, ch_names)
    composites = compute_baseline_composites(channel_powers)
    baseline_metrics = assemble_baseline_metrics(channel_powers, composites, baseline_data)

    print("\nBaseline metrics assembled:")
    #print(json.dumps(baseline_metrics, indent=2))

# N-back task window metrics (frontal theta, theta/alpha)
nback_task_metrics = compute_nback_task_window_metrics(raw_clean, events, event_id, ch_names)

# N-back ERP epochs -> P300
nback_erp_epochs, nback_erp_total, nback_erp_kept, nback_erp_artifact_rate = compute_nback_erp_epochs(raw_clean, events, event_id, ch_names)
p300_metrics = compute_p300(nback_erp_epochs, ch_names)

# Alpha ERD
erd_results, erd_artifact_rate = compute_alpha_erd(raw_clean, events, event_id, ch_names, channel_quality=channel_quality)

# RT pre-stimulus beta
rt_beta_results, rt_beta_artifact_rate = compute_rt_beta_prestimulus(raw_clean, events, event_id, ch_names)

# RT ERP epochs
rt_erp_epochs, rt_erp_total, rt_erp_kept, rt_erp_artifact_rate = compute_rt_erp_epochs(raw_clean, events, event_id, ch_names)

"""print("\n--- Epoching complete ---")
print(f"N-back ERP artifact rate:  {nback_erp_artifact_rate:.1f}%")
print(f"Alpha ERD artifact rate:   {erd_artifact_rate:.1f}%")
print(f"RT beta artifact rate:     {rt_beta_artifact_rate:.1f}%")
print(f"RT ERP artifact rate:      {rt_erp_artifact_rate:.1f}%")"""

# Behavioral metrics
nback_behavioral, rt_behavioral = compute_behavioral_metrics(trials_data)

# Assemble full metrics JSON
session_id = session_data.get('session_id', xdf_filename.replace('.xdf', ''))

metrics = assemble_session_metrics(
    session_id = session_id,
    pipeline_version = '1.0',
    baseline_metrics = baseline_metrics,
    nback_task_metrics = nback_task_metrics,
    p300_metrics = p300_metrics,
    erd_results = erd_results,
    nback_erp_total = nback_erp_total,
    nback_erp_kept     = nback_erp_kept,
    nback_erp_artifact_rate = nback_erp_artifact_rate,
    erd_artifact_rate  = erd_artifact_rate,
    rt_beta_results    = rt_beta_results,
    rt_erp_total       = rt_erp_total,
    rt_erp_kept        = rt_erp_kept,
    rt_beta_artifact_rate = rt_beta_artifact_rate,
    rt_erp_artifact_rate  = rt_erp_artifact_rate,
    nback_behavioral   = nback_behavioral,
    rt_behavioral      = rt_behavioral,
    session_data       = session_data,
    eeg_data           = eeg_data
)

output_path = write_analyzed_json(metrics, session_id)
print(json.dumps(metrics, indent=2, cls=NumpyEncoder))
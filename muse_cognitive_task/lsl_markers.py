"""
lsl_markers.py — LSL marker outlet for cognitive task event logging.

Usage pattern (NFR-1 timing requirement):
    # Draw stimulus to back buffer first
    screen.blit(stimulus_surface, pos)
    # Push marker + flip in immediate succession — same code block
    markers.push(Markers.NBACK_STIMULUS_TARGET)
    pygame.display.flip()

The LSL push_sample call is ~10–30 µs; the subsequent flip() is the true
timing anchor. Keeping them adjacent minimises stimulus-to-marker jitter.
"""

try:
    from pylsl import StreamInfo, StreamOutlet
    try:
        from pylsl import local_clock          # pylsl < 1.16
    except ImportError:
        from pylsl.lib import local_clock      # pylsl >= 1.16
    _LSL_AVAILABLE = True
except ImportError:
    _LSL_AVAILABLE = False

import time
from typing import Union


# ---------------------------------------------------------------------------
# Marker string constants — import this class in analysis scripts too so
# marker names stay in sync between acquisition and processing.
# ---------------------------------------------------------------------------

class Markers:
    SESSION_START             = "SESSION_START"
    SESSION_END               = "SESSION_END"

    BASELINE_START            = "BASELINE_START"
    BASELINE_END              = "BASELINE_END"

    NBACK_START               = "NBACK_START"
    NBACK_STIMULUS_TARGET     = "NBACK_STIMULUS_TARGET"
    NBACK_STIMULUS_NONTARGET  = "NBACK_STIMULUS_NONTARGET"
    NBACK_RESPONSE_CORRECT    = "NBACK_RESPONSE_CORRECT"
    NBACK_RESPONSE_INCORRECT  = "NBACK_RESPONSE_INCORRECT"
    NBACK_MISS                = "NBACK_MISS"
    NBACK_END                 = "NBACK_END"

    RT_START                  = "RT_START"
    RT_FOREPERIOD_START       = "RT_FOREPERIOD_START"
    RT_STIMULUS_ON            = "RT_STIMULUS_ON"
    RT_RESPONSE               = "RT_RESPONSE"
    RT_FALSE_START            = "RT_FALSE_START"
    RT_END                    = "RT_END"

    PHASE_TRANSITION          = "PHASE_TRANSITION"

    @staticmethod
    def phase_transition(phase: str) -> str:
        """Return a compound marker string, e.g. 'PHASE_TRANSITION:NBACK'."""
        return f"PHASE_TRANSITION:{phase}"


# ---------------------------------------------------------------------------
# No-op fallback used when pylsl is not installed (unit tests, dry runs).
# ---------------------------------------------------------------------------

class _NullOutlet:
    """Prints markers to stdout; no LSL dependency required."""

    def push(self, marker: str) -> float:
        ts = time.monotonic()
        print(f"[LSL-NULL] {marker}  t={ts:.6f}")
        return ts

    def close(self):
        pass


# ---------------------------------------------------------------------------
# Real LSL outlet.
# ---------------------------------------------------------------------------

class _LSLOutlet:
    STREAM_NAME    = "CognitiveTaskMarkers"
    STREAM_TYPE    = "Markers"
    CHANNEL_COUNT  = 1
    NOMINAL_SRATE  = 0          # irregular / event-driven stream
    CHANNEL_FORMAT = "string"
    SOURCE_ID      = "muse_cognitive_task_v1"

    def __init__(self):
        info = StreamInfo(
            name=self.STREAM_NAME,
            type=self.STREAM_TYPE,
            channel_count=self.CHANNEL_COUNT,
            nominal_srate=self.NOMINAL_SRATE,
            channel_format=self.CHANNEL_FORMAT,
            source_id=self.SOURCE_ID,
        )
        self._outlet = StreamOutlet(info)

    def push(self, marker: str) -> float:
        """
        Push a string marker and return the LSL clock timestamp.

        Capture the timestamp explicitly with local_clock() so the returned
        value is usable for jitter logging even if push_sample() is non-blocking.
        Call this in the same code block as pygame.display.flip().
        """
        ts = local_clock()
        self._outlet.push_sample([marker], timestamp=ts)
        return ts

    def close(self):
        # Nulling the reference lets the StreamOutlet destructor fire promptly
        # and unregisters the stream from the LSL network.
        self._outlet = None


# ---------------------------------------------------------------------------
# Public factory — always returns an object with the same .push() / .close()
# interface regardless of whether pylsl is installed.
# ---------------------------------------------------------------------------

def create_marker_stream() -> "Union[_LSLOutlet, _NullOutlet]":
    """
    Return an active marker outlet.

    Uses the real LSL outlet when pylsl is available; falls back to a
    stdout-logging no-op so the task can run without an LSL environment
    (useful for UI testing and development).
    """
    if _LSL_AVAILABLE:
        outlet = _LSLOutlet()
        print("[LSL] Marker stream created — consumers can now resolve it.")
    else:
        outlet = _NullOutlet()
        print("[LSL] pylsl not found — using null outlet (no EEG sync).")
    return outlet

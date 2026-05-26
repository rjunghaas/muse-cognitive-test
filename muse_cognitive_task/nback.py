"""
nback.py — N-Back task implementation.

Stimulus timing (per neuroscience standard, FR-3):
    Stimulus ON  : NBACK_STIMULUS_DURATION_MS  (500 ms)
    Blank ISI    : NBACK_ISI_MS                (2000 ms)
    Trial window : 2500 ms total — response accepted throughout

Marker timing (NFR-1):
    Onset marker is pushed in the two lines immediately before
    pygame.display.flip() on the first frame of each trial.
    No operations are interleaved between markers.push() and flip().

Returns:
    int — the random seed used for sequence generation (saved in the
    session JSON sidecar for full reproducibility, NFR-3).
"""

import random
import pygame
from typing import List, Tuple, Optional

from config import (
    NBACK_LEVEL, NBACK_TRIALS, NBACK_SEED,
    NBACK_STIMULUS_DURATION_MS, NBACK_ISI_MS,
    DEBUG,
)
from lsl_markers import Markers
from exceptions import EarlyExit


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

BLACK   = (  0,   0,   0)
WHITE   = (255, 255, 255)
GRAY    = (128, 128, 128)
LGRAY   = (200, 200, 200)
DGRAY   = ( 45,  45,  45)
GREEN   = ( 60, 200,  60)
RED_FB  = (220,  60,  60)

FEEDBACK_MS = 200          # feedback dot visible for 200 ms (FR-3)
LETTERS     = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")


# ---------------------------------------------------------------------------
# Sequence generation
# ---------------------------------------------------------------------------

def _generate_sequence(
    n_level: int,
    num_trials: int,
    seed: Optional[int],
) -> Tuple[List[str], List[bool], int]:
    """
    Build a pseudorandom N-back stimulus sequence.

    Constraints (FR-3):
      - First n_level positions cannot be targets (no comparison available)
      - 25–33% of all trials are targets
      - No more than 3 consecutive targets

    Returns (sequence, is_target, seed_used).
    """
    if seed is None:
        seed = random.randint(0, 2 ** 31 - 1)
    rng = random.Random(seed)

    target_min = round(num_trials * 0.25)
    target_max = round(num_trials * 0.33)

    sequence: List[str] = []
    is_target: List[bool] = []
    consecutive = 0

    # Seed the first n_level positions — these cannot be targets
    for _ in range(n_level):
        sequence.append(rng.choice(LETTERS))
        is_target.append(False)

    for i in range(n_level, num_trials):
        remaining    = num_trials - i   # trials left including this one
        hits_so_far  = sum(is_target)
        hits_needed  = target_min - hits_so_far

        # Hard constraints — override the random draw when necessary
        force_target    = hits_needed > 0 and hits_needed >= remaining
        force_nontarget = consecutive >= 3 or hits_so_far >= target_max

        if force_target:
            make_target = True
        elif force_nontarget:
            make_target = False
        else:
            make_target = rng.random() < 0.30   # ~30% base rate

        nback_letter = sequence[i - n_level]

        if make_target:
            letter = nback_letter
            consecutive += 1
        else:
            choices = [l for l in LETTERS if l != nback_letter]
            letter  = rng.choice(choices)
            consecutive = 0

        sequence.append(letter)
        is_target.append(make_target)

    return sequence, is_target, seed


# ---------------------------------------------------------------------------
# Debug output
# ---------------------------------------------------------------------------

def _debug_print_sequence(
    sequence: List[str],
    is_target: List[bool],
    n_level: int,
    seed: int,
) -> None:
    """Print the full stimulus sequence to the terminal for manual verification."""
    total   = len(sequence)
    n_targs = sum(is_target)
    print(f"\n{'=' * 64}")
    print(f"  N-Back DEBUG   N={n_level}   trials={total}   seed={seed}")
    print(f"  Targets: {n_targs}/{total} ({100 * n_targs / total:.1f}%)")
    print(f"{'─' * 64}")
    print(f"  {'#':>4}  {'Letter':>6}  {'Type':<18}  Note")
    print(f"{'─' * 64}")
    for i, (letter, tgt) in enumerate(zip(sequence, is_target)):
        nback = sequence[i - n_level] if i >= n_level else "—"
        if i < n_level:
            tag  = "seed"
            note = "(no comparison yet)"
        elif tgt:
            tag  = "TARGET  ◀"
            note = f"matches [{nback}] {n_level} back"
        else:
            tag  = "nontarget"
            note = f"n-back was [{nback}]"
        print(f"  {i + 1:>4}  {letter:>6}  {tag:<18}  {note}")
    print(f"{'=' * 64}\n")


# ---------------------------------------------------------------------------
# Instruction screen (FR-7)
# ---------------------------------------------------------------------------

def _show_instructions(screen, clock, fonts, n_level: int) -> None:
    font_lg, font_md, font_sm = fonts
    sh = screen.get_height()

    lines = [
        (f"{n_level}-Back Task",                                       font_lg, WHITE),
        ("",                                                            font_sm, GRAY),
        ("A letter will flash on screen.",                              font_md, LGRAY),
        (f"Press  Space  if it matches the letter",                     font_md, LGRAY),
        (f"from  {n_level}  trials ago.",                               font_md, LGRAY),
        ("",                                                            font_sm, GRAY),
        ("Respond as quickly and accurately as you can.",               font_sm, GRAY),
        ("It is normal to feel uncertain at first.",                    font_sm, GRAY),
        ("",                                                            font_sm, GRAY),
        ("Press  Space  to begin.",                                     font_md, WHITE),
    ]

    while True:
        clock.tick(60)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                raise EarlyExit
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    raise EarlyExit
                if event.key == pygame.K_SPACE:
                    return

        screen.fill(BLACK)
        y = int(sh * 0.16)
        for text, font, color in lines:
            surf = font.render(text, True, color)
            screen.blit(surf, ((screen.get_width() - surf.get_width()) // 2, y))
            y += font.get_linesize() + int(sh * 0.006)
        pygame.display.flip()


# ---------------------------------------------------------------------------
# Trial counter HUD
# ---------------------------------------------------------------------------

def _draw_hud(screen, font_sm, trial_idx: int, num_trials: int,
              n_level: int) -> None:
    sw, sh = screen.get_size()

    # Trial counter — top-left corner
    counter_surf = font_sm.render(f"{trial_idx + 1} / {num_trials}", True, DGRAY)
    screen.blit(counter_surf, (int(sw * 0.04), int(sh * 0.05)))

    # N-level reminder — bottom centre, subtle
    hint = f"Press Space if the letter matches the one shown  {n_level}  trial(s) ago"
    hint_surf = font_sm.render(hint, True, GRAY)
    screen.blit(hint_surf, ((sw - hint_surf.get_width()) // 2, int(sh * 0.88)))


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run_nback(screen, clock, markers, log, fonts) -> int:
    """
    Run the full N-Back phase.

    Returns the integer seed used for sequence generation.
    Raises EarlyExit on Escape.
    """
    font_lg, font_md, font_sm = fonts
    sw, sh = screen.get_size()
    cx, cy = sw // 2, sh // 2

    # Stimulus letter rendered large; sized as a fraction of screen height (NFR-2)
    stim_font = pygame.font.SysFont("monospace", int(sh * 0.22))

    # ── Sequence ────────────────────────────────────────────────────────────
    sequence, is_target, seed = _generate_sequence(NBACK_LEVEL, NBACK_TRIALS, NBACK_SEED)

    if DEBUG:
        _debug_print_sequence(sequence, is_target, NBACK_LEVEL, seed)

    # ── Instructions ────────────────────────────────────────────────────────
    _show_instructions(screen, clock, fonts, NBACK_LEVEL)

    # ── Phase marker ────────────────────────────────────────────────────────
    markers.push(Markers.NBACK_START)

    # ── Trial loop ──────────────────────────────────────────────────────────
    trial_duration_ms = NBACK_STIMULUS_DURATION_MS + NBACK_ISI_MS  # 2500 ms

    hits = misses = false_alarms = correct_rejections = 0

    for trial_idx, (letter, target) in enumerate(zip(sequence, is_target)):

        trial_start   = pygame.time.get_ticks()
        marker_pushed = False   # onset marker fires exactly once, first frame only
        responded     = False
        rt_ms: Optional[int] = None
        response_type: Optional[str] = None
        feedback_col  = None
        feedback_t    = None

        # Pre-render stimulus surface so blit is cheap inside the loop
        stim_surf = stim_font.render(letter, True, WHITE)
        stim_rect = stim_surf.get_rect(center=(cx, cy))

        # Feedback dot geometry
        fb_radius = max(8, int(sh * 0.013))
        fb_pos    = (cx, int(sh * 0.76))

        while True:
            clock.tick(60)
            now     = pygame.time.get_ticks()
            elapsed = now - trial_start

            if elapsed >= trial_duration_ms:
                break

            in_stim = elapsed < NBACK_STIMULUS_DURATION_MS

            # ── Events ──────────────────────────────────────────────────────
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    raise EarlyExit
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        raise EarlyExit
                    if event.key == pygame.K_SPACE and not responded:
                        responded = True
                        rt_ms     = now - trial_start
                        if target:
                            markers.push(Markers.NBACK_RESPONSE_CORRECT)
                            response_type = "hit"
                            feedback_col  = GREEN
                        else:
                            markers.push(Markers.NBACK_RESPONSE_INCORRECT)
                            response_type = "false_alarm"
                            feedback_col  = RED_FB
                        feedback_t = now

            # ── Draw ────────────────────────────────────────────────────────
            screen.fill(BLACK)

            if in_stim:
                screen.blit(stim_surf, stim_rect)

            if feedback_t is not None and (now - feedback_t) < FEEDBACK_MS:
                pygame.draw.circle(screen, feedback_col, fb_pos, fb_radius)

            _draw_hud(screen, font_sm, trial_idx, NBACK_TRIALS, NBACK_LEVEL)

            # ── Onset marker + flip (NFR-1) ──────────────────────────────────
            # On the first frame: push the onset marker, then flip immediately.
            # Nothing is interleaved between markers.push() and display.flip().
            # On all subsequent frames: flip only.
            if not marker_pushed:
                onset = (Markers.NBACK_STIMULUS_TARGET
                         if target else Markers.NBACK_STIMULUS_NONTARGET)
                markers.push(onset)      # ← push
                marker_pushed = True
            pygame.display.flip()        # ← flip  (same block, no gap)

        # ── End-of-trial scoring ─────────────────────────────────────────────
        if target and not responded:
            markers.push(Markers.NBACK_MISS)
            response_type = "miss"
        elif not target and not responded:
            response_type = "correct_rejection"

        if   response_type == "hit":                hits               += 1
        elif response_type == "miss":               misses             += 1
        elif response_type == "false_alarm":        false_alarms       += 1
        elif response_type == "correct_rejection":  correct_rejections += 1

        log.add({
            "phase":    "nback",
            "trial":    trial_idx + 1,
            "letter":   letter,
            "target":   target,
            "response": response_type,
            "rt_ms":    rt_ms,
        })

    # ── Phase end marker ────────────────────────────────────────────────────
    markers.push(Markers.NBACK_END)

    n_targets  = sum(is_target)
    n_trials   = len(sequence)
    accuracy   = round(100 * (hits + correct_rejections) / n_trials, 1)

    return {
        "seed":                seed,
        "n_trials":            n_trials,
        "n_targets":           n_targets,
        "hits":                hits,
        "misses":              misses,
        "false_alarms":        false_alarms,
        "correct_rejections":  correct_rejections,
        "accuracy_pct":        accuracy,
    }

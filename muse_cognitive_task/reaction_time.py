"""
reaction_time.py — Simple reaction-time task with jittered foreperiod.

Trial structure:
    Foreperiod  1500–3500 ms   fixation cross, random duration (NFR anti-anticipation)
    Stimulus    until response  filled green circle, centred, sized relative to screen
    ITI         500 ms          blank screen

Foreperiod timing: pygame.time.get_ticks() delta — no time.sleep() (NFR-1).

Marker timing (NFR-1):
    RT_STIMULUS_ON is pushed in the two lines immediately before
    pygame.display.flip() on the first stimulus frame — identical pattern
    to the nback.py onset marker.

False starts:
    Spacebar during foreperiod → RT_FALSE_START marker, false_start count++,
    foreperiod resets with a new random duration and a new RT_FOREPERIOD_START
    marker.  A brief "Too early!" message is shown during the reset period.
    False starts do not consume a trial slot.

Returns a dict:
    rt_list_ms        — per-trial RT in ms (None for missed/timeout trials)
    false_start_count — total false starts across the session
    mean_rt_ms        — mean of valid RTs, rounded to 1 dp (None if no valid RTs)
    std_rt_ms         — sample std of valid RTs, rounded to 1 dp (None if < 2 valid)
"""

import math
import random
import pygame
from typing import Dict, Any, List, Optional

from config import RT_TRIALS, RT_FOREPERIOD_MIN_MS, RT_FOREPERIOD_MAX_MS, DEBUG
from lsl_markers import Markers
from exceptions import EarlyExit


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

BLACK  = (  0,   0,   0)
WHITE  = (255, 255, 255)
GRAY   = (128, 128, 128)
LGRAY  = (200, 200, 200)
DGRAY  = ( 45,  45,  45)
GREEN  = ( 60, 200,  60)
ORANGE = (255, 140,   0)

RESPONSE_TIMEOUT_MS  = 2000   # max wait for keypress after stimulus onset
ITI_MS               = 500    # blank inter-trial interval after response/timeout
FALSE_START_MSG_MS   = 500    # duration of "Too early!" on-screen label


# ---------------------------------------------------------------------------
# Statistics helpers (no numpy)
# ---------------------------------------------------------------------------

def _mean(values: List[float]) -> float:
    return sum(values) / len(values)


def _stdev(values: List[float]) -> float:
    """Sample standard deviation (divides by N-1)."""
    if len(values) < 2:
        return 0.0
    m = _mean(values)
    return math.sqrt(sum((x - m) ** 2 for x in values) / (len(values) - 1))


# ---------------------------------------------------------------------------
# Instruction screen (FR-7)
# ---------------------------------------------------------------------------

def _show_instructions(screen, clock, fonts) -> None:
    font_lg, font_md, font_sm = fonts
    sh = screen.get_height()

    lines = [
        ("Reaction Time Task",                              font_lg, WHITE),
        ("",                                                font_sm, GRAY),
        ("A green circle will appear on screen.",           font_md, LGRAY),
        ("Press  Space  as quickly as possible.",           font_md, LGRAY),
        ("",                                                font_sm, GRAY),
        ("Do not press Space before the circle appears.",   font_sm, GRAY),
        ("",                                                font_sm, GRAY),
        ("Press  Space  to begin.",                         font_md, WHITE),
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
# Shared draw helpers
# ---------------------------------------------------------------------------

def _draw_fixation(screen, color=WHITE) -> None:
    """Proportional fixation cross centred on screen."""
    sw, sh    = screen.get_size()
    cx, cy    = sw // 2, sh // 2
    arm_len   = int(sh * 0.045)
    thickness = max(3, int(sh * 0.006))
    pygame.draw.rect(screen, color,
                     (cx - thickness // 2, cy - arm_len, thickness, arm_len * 2))
    pygame.draw.rect(screen, color,
                     (cx - arm_len, cy - thickness // 2, arm_len * 2, thickness))


def _draw_hud(screen, font_sm,
              trial_num: int, total: int,
              false_starts: int,
              false_start_msg_t: Optional[int]) -> None:
    sw, sh = screen.get_size()

    # Trial counter — top-left
    ctr_surf = font_sm.render(f"Trial {trial_num} of {total}", True, DGRAY)
    screen.blit(ctr_surf, (int(sw * 0.04), int(sh * 0.05)))

    # False-start tally — top-right (only if any occurred)
    if false_starts > 0:
        fs_surf = font_sm.render(f"False starts: {false_starts}", True, DGRAY)
        screen.blit(fs_surf,
                    (sw - fs_surf.get_width() - int(sw * 0.04), int(sh * 0.05)))

    # "Too early!" label — centred, fades after FALSE_START_MSG_MS
    if false_start_msg_t is not None:
        if pygame.time.get_ticks() - false_start_msg_t < FALSE_START_MSG_MS:
            msg_surf = font_sm.render("Too early!", True, ORANGE)
            screen.blit(msg_surf,
                        ((sw - msg_surf.get_width()) // 2, int(sh * 0.68)))


# ---------------------------------------------------------------------------
# Debug summary
# ---------------------------------------------------------------------------

def _debug_print_summary(rt_list: List[Optional[int]],
                          false_starts: int,
                          mean_rt: Optional[float],
                          std_rt: Optional[float]) -> None:
    valid = [rt for rt in rt_list if rt is not None]
    misses = len(rt_list) - len(valid)
    print(f"\n{'=' * 52}")
    print(f"  RT DEBUG   trials={len(rt_list)}   false_starts={false_starts}")
    print(f"  Responded: {len(valid)}/{len(rt_list)}   Missed/timeout: {misses}")
    if mean_rt is not None:
        print(f"  Mean RT:   {mean_rt:.1f} ms")
        print(f"  Std RT:    {std_rt:.1f} ms" if std_rt is not None else "  Std RT:   n/a")
    print(f"{'─' * 52}")
    print(f"  {'#':>4}  {'RT (ms)':>10}  {'FP (ms)':>10}")
    print(f"{'─' * 52}")
    for i, rt in enumerate(rt_list):
        rt_str = f"{rt}" if rt is not None else "timeout"
        print(f"  {i + 1:>4}  {rt_str:>10}")
    print(f"{'=' * 52}\n")


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run_reaction_time(screen, clock, markers, log, fonts) -> Dict[str, Any]:
    """
    Run the full Reaction Time phase.

    Returns
    -------
    dict with keys:
        rt_list_ms        : List[Optional[int]]
        false_start_count : int
        mean_rt_ms        : Optional[float]
        std_rt_ms         : Optional[float]
    """
    font_lg, font_md, font_sm = fonts
    sw, sh = screen.get_size()
    cx, cy = sw // 2, sh // 2

    circle_radius = int(sh * 0.08)   # ~72 px at 900 px height — localised, not full-flash

    # ── Instructions ────────────────────────────────────────────────────────
    _show_instructions(screen, clock, fonts)

    # ── Phase start marker ───────────────────────────────────────────────────
    markers.push(Markers.RT_START)

    # ── State ────────────────────────────────────────────────────────────────
    trial_num:   int                  = 0   # completed trials (0-indexed internally)
    false_starts: int                 = 0
    rt_list:     List[Optional[int]]  = []

    # ── Trial loop ───────────────────────────────────────────────────────────
    while trial_num < RT_TRIALS:

        # ── FOREPERIOD ───────────────────────────────────────────────────────
        fp_ms    = random.randint(RT_FOREPERIOD_MIN_MS, RT_FOREPERIOD_MAX_MS)
        fp_start = pygame.time.get_ticks()
        markers.push(Markers.RT_FOREPERIOD_START)

        false_start_msg_t: Optional[int] = None

        while True:
            clock.tick(60)
            now     = pygame.time.get_ticks()
            elapsed = now - fp_start

            if elapsed >= fp_ms:
                break   # foreperiod complete — proceed to stimulus

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    raise EarlyExit
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        raise EarlyExit
                    if event.key == pygame.K_SPACE:
                        # ── False start ──────────────────────────────────────
                        markers.push(Markers.RT_FALSE_START)
                        false_starts       += 1
                        false_start_msg_t   = pygame.time.get_ticks()
                        # Reset with a fresh random foreperiod
                        fp_ms    = random.randint(RT_FOREPERIOD_MIN_MS,
                                                  RT_FOREPERIOD_MAX_MS)
                        fp_start = pygame.time.get_ticks()
                        markers.push(Markers.RT_FOREPERIOD_START)

            screen.fill(BLACK)
            _draw_fixation(screen)
            _draw_hud(screen, font_sm,
                      trial_num + 1, RT_TRIALS,
                      false_starts, false_start_msg_t)
            pygame.display.flip()

        # ── STIMULUS ─────────────────────────────────────────────────────────
        stim_start    = pygame.time.get_ticks()
        stim_pushed   = False
        responded     = False
        rt_ms: Optional[int] = None

        while True:
            clock.tick(60)
            now     = pygame.time.get_ticks()
            elapsed = now - stim_start

            if elapsed >= RESPONSE_TIMEOUT_MS:
                break   # no response within window — log as miss

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    raise EarlyExit
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        raise EarlyExit
                    if event.key == pygame.K_SPACE and not responded:
                        rt_ms     = now - stim_start
                        responded = True
                        markers.push(Markers.RT_RESPONSE)

            screen.fill(BLACK)
            _draw_fixation(screen)
            pygame.draw.circle(screen, GREEN, (cx, cy), circle_radius)
            _draw_hud(screen, font_sm,
                      trial_num + 1, RT_TRIALS,
                      false_starts, None)

            # ── Onset marker + flip (NFR-1) ───────────────────────────────────
            # On the first stimulus frame: push RT_STIMULUS_ON, then flip.
            # Nothing is interleaved between markers.push() and display.flip().
            # On all subsequent frames: flip only.
            if not stim_pushed:
                markers.push(Markers.RT_STIMULUS_ON)   # ← push
                stim_pushed = True
            pygame.display.flip()                       # ← flip  (same block, no gap)

            if responded:
                break

        # ── ITI (blank, 500 ms) ──────────────────────────────────────────────
        iti_start = pygame.time.get_ticks()
        while pygame.time.get_ticks() - iti_start < ITI_MS:
            clock.tick(60)
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    raise EarlyExit
                if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    raise EarlyExit
            screen.fill(BLACK)
            _draw_hud(screen, font_sm,
                      trial_num + 1, RT_TRIALS,
                      false_starts, None)
            pygame.display.flip()

        # ── Log trial ────────────────────────────────────────────────────────
        rt_list.append(rt_ms)
        log.add({
            "phase":          "rt",
            "trial":          trial_num + 1,
            "fp_duration_ms": fp_ms,
            "rt_ms":          rt_ms,
            "responded":      responded,
        })
        trial_num += 1

    # ── Phase end marker ─────────────────────────────────────────────────────
    markers.push(Markers.RT_END)

    # ── Summary statistics ───────────────────────────────────────────────────
    valid_rts = [rt for rt in rt_list if rt is not None]
    mean_rt   = round(_mean(valid_rts),  1) if valid_rts           else None
    std_rt    = round(_stdev(valid_rts), 1) if len(valid_rts) >= 2 else None

    if DEBUG:
        _debug_print_summary(rt_list, false_starts, mean_rt, std_rt)

    return {
        "rt_list_ms":        rt_list,
        "false_start_count": false_starts,
        "mean_rt_ms":        mean_rt,
        "std_rt_ms":         std_rt,
    }

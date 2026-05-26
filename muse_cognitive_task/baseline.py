"""
baseline.py — Questionnaire, inter-phase instructions, and eyes-closed fixation.

Phase flow:
    1. Questionnaire  — one question at a time, keyboard + dropdown input
    2. Instruction screen (FR-7) — user presses Space to begin
    3. Fixation cross + 2-minute countdown — auto-advances, no user input
    4. BASELINE_END marker emitted, covariates dict returned to main.py

Timing note (NFR-1): BASELINE_START is pushed immediately before display.flip()
on the first fixation frame.  BASELINE_END is pushed immediately before the
final flip that clears the screen.  Both timestamps land within the same frame
as the visual change — no pre- or post-flip delays.
"""

import array
import math
import pygame

from config import BASELINE_DURATION_SECONDS
from lsl_markers import Markers
from exceptions import EarlyExit


# ---------------------------------------------------------------------------
# Colors (kept local — main.py defines its own; no shared color module needed)
# ---------------------------------------------------------------------------
BLACK   = (  0,   0,   0)
WHITE   = (255, 255, 255)
GRAY    = (120, 120, 120)
LGRAY   = (200, 200, 200)
DGRAY   = ( 50,  50,  50)
HILIGHT = ( 60, 160, 230)   # dropdown highlight
RED_ERR = (220,  60,  60)


# ---------------------------------------------------------------------------
# Questionnaire definition
# Each question dict:
#   id           — key in the returned covariates dict
#   label        — text shown to participant
#   type         — "numeric" | "dropdown"
#   options      — list of display strings (dropdown only)
#   values       — list of Python values parallel to options
#   conditional_on / show_if — optional; question is shown only when the
#                              named prior answer equals show_if
# ---------------------------------------------------------------------------

QUESTIONS = [
    {
        "id":    "sleep_hours",
        "label": "Hours of sleep last night?",
        "hint":  "Type a number (0.0 – 12.0, in 0.5 steps)   Enter to confirm",
        "type":  "numeric",
    },
    {
        "id":      "sleep_quality",
        "label":   "Sleep quality?",
        "type":    "dropdown",
        "options": ["1 – terrible", "2 – poor", "3 – fair", "4 – good", "5 – excellent"],
        "values":  [1, 2, 3, 4, 5],
    },
    {
        "id":      "caffeine_last_2hr",
        "label":   "Caffeine in the last 2 hours?",
        "type":    "dropdown",
        "options": ["No", "Yes"],
        "values":  [False, True],
    },
    {
        "id":             "caffeine_cups_equivalent",
        "label":          "How many cups?",
        "type":           "dropdown",
        "options":        ["1 cup", "2 cups", "3+ cups"],
        "values":         [1, 2, 3],
        "conditional_on": "caffeine_last_2hr",
        "show_if":        True,
    },
    {
        "id":      "alcohol_last_12hr",
        "label":   "Alcohol in the last 12 hours?",
        "type":    "dropdown",
        "options": ["No", "Yes"],
        "values":  [False, True],
    },
    {
        "id":      "exercise_today",
        "label":   "Exercise today?",
        "type":    "dropdown",
        "options": ["None", "Light", "Moderate", "Intense"],
        "values":  ["none", "light", "moderate", "intense"],
    },
    {
        "id":      "hours_since_meal",
        "label":   "Time since last meal?",
        "type":    "dropdown",
        "options": ["Under 1 hour", "1 – 3 hours", "3+ hours"],
        "values":  ["<1hr", "1-3hrs", "3+hrs"],
    },
    {
        "id":      "stress_level",
        "label":   "Stress level right now?",
        "hint":    "1 = extremely stressed   ·   5 = not stressed at all",
        "type":    "dropdown",
        "options": ["1 – extremely stressed", "2", "3", "4", "5 – not stressed"],
        "values":  [1, 2, 3, 4, 5],
    },
    {
        "id":      "mood",
        "label":   "Overall mood right now?",
        "hint":    "1 = very low   ·   5 = very high",
        "type":    "dropdown",
        "options": ["1 – very low", "2", "3", "4", "5 – very high"],
        "values":  [1, 2, 3, 4, 5],
    },
]


# ---------------------------------------------------------------------------
# Layout helpers
# ---------------------------------------------------------------------------

def _center_x(screen, surface) -> int:
    return (screen.get_width() - surface.get_width()) // 2


def _render_centered(screen, surface, y: int) -> None:
    screen.blit(surface, (_center_x(screen, surface), y))


def _render_text(screen, font, text: str, color, y: int) -> None:
    surf = font.render(text, True, color)
    _render_centered(screen, surf, y)


def _progress_label(current: int, total: int, font, color=GRAY):
    return font.render(f"Question {current} of {total}", True, color)


# ---------------------------------------------------------------------------
# Numeric input widget (sleep hours only)
# ---------------------------------------------------------------------------

def _validate_sleep_hours(text: str):
    """Returns (float_value, error_string).  error_string is None on success."""
    text = text.strip()
    if not text:
        return None, "Please enter a value."
    try:
        val = float(text)
    except ValueError:
        return None, "Numbers only (e.g.  7.5)"
    if val < 0.0 or val > 12.0:
        return None, "Must be between 0.0 and 12.0."
    # 0.5-increment check: val × 2 must be a whole number
    if abs(round(val * 2) - val * 2) > 1e-6:
        return None, "Must be a multiple of 0.5  (e.g.  6.0 or 6.5)"
    return val, None


def _ask_numeric(screen, clock, fonts, q, q_index, q_total) -> float:
    """
    Full-screen numeric text-entry widget.
    Returns the validated float value.
    Raises EarlyExit on Escape.
    """
    font_lg, font_md, font_sm = fonts
    sw, sh = screen.get_size()

    raw = ""
    error = ""
    cursor_visible = True
    cursor_ms = 0

    while True:
        dt = clock.tick(60)
        cursor_ms += dt
        if cursor_ms >= 500:
            cursor_visible = not cursor_visible
            cursor_ms = 0

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                raise EarlyExit
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    raise EarlyExit
                elif event.key == pygame.K_RETURN:
                    val, err = _validate_sleep_hours(raw)
                    if err:
                        error = err
                    else:
                        return val
                elif event.key == pygame.K_BACKSPACE:
                    raw = raw[:-1]
                    error = ""
                else:
                    ch = event.unicode
                    # Accept digits and a single decimal point silently;
                    # reject everything else without feedback (FR-2 spec).
                    if ch in "0123456789" or (ch == "." and "." not in raw):
                        if len(raw) < 5:
                            raw += ch
                            error = ""

        screen.fill(BLACK)

        prog = _progress_label(q_index, q_total, font_sm)
        screen.blit(prog, (int(sw * 0.05), int(sh * 0.06)))

        _render_text(screen, font_lg, q["label"], WHITE, int(sh * 0.22))

        hint = q.get("hint", "Enter a value, then press Enter")
        _render_text(screen, font_sm, hint, GRAY, int(sh * 0.32))

        # Input box
        box_w = int(sw * 0.22)
        box_h = int(sh * 0.08)
        box_x = (sw - box_w) // 2
        box_y = int(sh * 0.44)
        pygame.draw.rect(screen, DGRAY, (box_x, box_y, box_w, box_h))
        pygame.draw.rect(screen, HILIGHT if not error else RED_ERR,
                         (box_x, box_y, box_w, box_h), 2)

        display_text = raw + ("|" if cursor_visible else " ")
        text_surf = font_lg.render(display_text, True, WHITE)
        screen.blit(text_surf, (box_x + 12, box_y + (box_h - text_surf.get_height()) // 2))

        if error:
            err_surf = font_sm.render(error, True, RED_ERR)
            _render_centered(screen, err_surf, int(sh * 0.58))

        pygame.display.flip()


# ---------------------------------------------------------------------------
# Dropdown widget
# ---------------------------------------------------------------------------

def _ask_dropdown(screen, clock, fonts, q, q_index, q_total):
    """
    Vertically-scrollable option list navigated with arrow keys.
    Also accepts digit keys 1–N as shortcuts.
    Returns the selected value.
    Raises EarlyExit on Escape.
    """
    font_lg, font_md, font_sm = fonts
    sw, sh = screen.get_size()

    options = q["options"]
    values  = q["values"]
    selected = 0

    row_h    = int(sh * 0.072)
    list_top = int(sh * 0.42)

    while True:
        clock.tick(60)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                raise EarlyExit
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    raise EarlyExit
                elif event.key == pygame.K_UP:
                    selected = (selected - 1) % len(options)
                elif event.key == pygame.K_DOWN:
                    selected = (selected + 1) % len(options)
                elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                    return values[selected]
                else:
                    # Digit shortcut (1-based)
                    digit = event.key - pygame.K_1
                    if 0 <= digit < len(options):
                        selected = digit

        screen.fill(BLACK)

        prog = _progress_label(q_index, q_total, font_sm)
        screen.blit(prog, (int(sw * 0.05), int(sh * 0.06)))

        _render_text(screen, font_lg, q["label"], WHITE, int(sh * 0.22))

        hint = q.get("hint", "")
        if hint:
            _render_text(screen, font_sm, hint, GRAY, int(sh * 0.33))

        _render_text(screen, font_sm,
                     "↑ ↓  to navigate   ·   Enter or Space to select",
                     GRAY, int(sh * 0.37))

        # Option rows
        for i, label in enumerate(options):
            row_y = list_top + i * row_h
            is_sel = (i == selected)

            # Highlight background
            if is_sel:
                bar_x = int(sw * 0.28)
                bar_w = int(sw * 0.44)
                pygame.draw.rect(screen, HILIGHT,
                                 (bar_x, row_y, bar_w, row_h - 4), border_radius=4)

            row_color = BLACK if is_sel else LGRAY
            row_surf  = font_md.render(f"  {label}", True, row_color)
            _render_centered(screen, row_surf, row_y + (row_h - row_surf.get_height()) // 2)

        pygame.display.flip()


# ---------------------------------------------------------------------------
# Questionnaire runner
# ---------------------------------------------------------------------------

def _run_questionnaire(screen, clock, fonts) -> dict:
    """
    Iterate through QUESTIONS, skip conditionals that don't apply.
    Returns the covariates dict.
    """
    answers: dict = {}
    visible_questions = []

    # Pre-compute visible list at start (conditionals re-evaluated inline below)
    # We walk the list dynamically so conditional questions can be inserted or
    # skipped based on earlier answers.

    i = 0
    while i < len(QUESTIONS):
        q = QUESTIONS[i]

        # Evaluate conditional
        if "conditional_on" in q:
            if answers.get(q["conditional_on"]) != q["show_if"]:
                # Skipped — store None so the JSON key still exists
                answers[q["id"]] = None
                i += 1
                continue

        visible_questions.append(q["id"])
        q_index = len(visible_questions)
        # Total is estimated; recalculate on each step to handle skipped items
        q_total = len(QUESTIONS)

        if q["type"] == "numeric":
            val = _ask_numeric(screen, clock, fonts, q, q_index, q_total)
        else:
            val = _ask_dropdown(screen, clock, fonts, q, q_index, q_total)

        answers[q["id"]] = val
        i += 1

    return answers


# ---------------------------------------------------------------------------
# Inter-phase instruction screen (FR-7)
# ---------------------------------------------------------------------------

def _show_instructions(screen, clock, fonts) -> None:
    font_lg, font_md, font_sm = fonts
    sh = screen.get_height()

    lines = [
        "Resting Baseline",
        "",
        "You will see a fixation cross for 2 minutes.",
        "Close your eyes, breathe naturally, and",
        "minimize movement.",
        "",
        "The task will continue automatically.",
        "",
        "Press  Space  to begin.",
    ]

    while True:
        clock.tick(60)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                raise EarlyExit
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    raise EarlyExit
                elif event.key == pygame.K_SPACE:
                    return

        screen.fill(BLACK)
        y = int(sh * 0.18)
        for line in lines:
            font = font_lg if line == lines[0] else font_md
            color = WHITE if line == lines[0] else LGRAY
            surf = font.render(line, True, color)
            _render_centered(screen, surf, y)
            y += font.get_linesize() + int(sh * 0.008)

        pygame.display.flip()


# ---------------------------------------------------------------------------
# Audio
# ---------------------------------------------------------------------------

def _make_beep(frequency: int = 880, duration_ms: int = 700,
               volume: float = 0.55) -> "pygame.mixer.Sound | None":
    """
    Synthesise a sine-wave tone matched to the current pygame mixer format.
    Returns None if the mixer is not initialised (so callers can guard cheaply).

    Generated once before the fixation loop; played at BASELINE_END so the
    participant knows to open their eyes without needing to watch the screen.
    """
    if not pygame.mixer.get_init():
        return None

    sample_rate, size, channels = pygame.mixer.get_init()
    n        = int(sample_rate * duration_ms / 1000)
    fade     = int(sample_rate * 0.015)          # 15 ms fade in/out — no clicks
    max_val  = (2 ** (abs(size) - 1)) - 1
    fmt      = "h" if abs(size) == 16 else "b"  # signed 16-bit or 8-bit

    buf = array.array(fmt)
    for i in range(n):
        env    = min(1.0, i / max(fade, 1), (n - i) / max(fade, 1))
        sample = int(volume * max_val * env * math.sin(
            2 * math.pi * frequency * i / sample_rate))
        for _ in range(channels):        # duplicate sample across all channels
            buf.append(sample)

    return pygame.mixer.Sound(buffer=buf)


# ---------------------------------------------------------------------------
# Fixation cross + countdown
# ---------------------------------------------------------------------------

def _draw_fixation(screen, color=WHITE) -> None:
    """Draw a proportional fixation cross centered on screen."""
    sw, sh = screen.get_size()
    cx, cy = sw // 2, sh // 2
    arm_len = int(sh * 0.045)
    thickness = max(3, int(sh * 0.006))
    pygame.draw.rect(screen, color,
                     (cx - thickness // 2, cy - arm_len, thickness, arm_len * 2))
    pygame.draw.rect(screen, color,
                     (cx - arm_len, cy - thickness // 2, arm_len * 2, thickness))


def _run_fixation(screen, clock, markers, fonts) -> None:
    """
    2-minute eyes-closed baseline with countdown timer and end-of-baseline beep.

    BASELINE_START is pushed on the first frame immediately before flip().
    BASELINE_END   is pushed on the last frame immediately before flip().
    The end beep plays on the same frame as BASELINE_END so the participant
    knows to open their eyes without watching the screen.
    Timer is driven by pygame.time.get_ticks() — no time.sleep() (NFR-1).
    """
    font_lg, font_md, font_sm = fonts
    sh = screen.get_height()
    duration_ms = BASELINE_DURATION_SECONDS * 1000
    first_frame = True
    beep_played = False

    # Generate the beep before the loop — synthesis is ~10 ms of CPU work
    # and must not happen inside the timing-sensitive frame loop.
    end_beep = _make_beep(frequency=880, duration_ms=700, volume=0.55)

    start_ticks = pygame.time.get_ticks()

    while True:
        clock.tick(60)

        elapsed_ms   = pygame.time.get_ticks() - start_ticks
        remaining_ms = max(0, duration_ms - elapsed_ms)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                raise EarlyExit
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                raise EarlyExit

        screen.fill(BLACK)
        _draw_fixation(screen)

        # Countdown  MM:SS
        mins = remaining_ms // 60000
        secs = (remaining_ms % 60000) // 1000
        timer_surf = font_md.render(f"{mins:01d}:{secs:02d}", True, GRAY)
        screen.blit(timer_surf,
                    (_center_x(screen, timer_surf), int(sh * 0.62)))

        instr_surf = font_sm.render("Close your eyes and relax.", True, DGRAY)
        screen.blit(instr_surf,
                    (_center_x(screen, instr_surf), int(sh * 0.70)))

        if first_frame:
            markers.push(Markers.BASELINE_START)
            first_frame = False

        if remaining_ms == 0:
            # Play beep so the participant knows to open their eyes,
            # then push BASELINE_END and flip — all in the same block.
            if end_beep and not beep_played:
                end_beep.play()
                beep_played = True
            markers.push(Markers.BASELINE_END)
            pygame.display.flip()
            return

        pygame.display.flip()


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run_baseline(screen, clock, markers, log, fonts) -> dict:
    """
    Run the full baseline phase.

    Returns:
        covariates (dict) — questionnaire responses for the session sidecar.
    """
    covariates = _run_questionnaire(screen, clock, fonts)
    _show_instructions(screen, clock, fonts)
    _run_fixation(screen, clock, markers, fonts)
    return covariates

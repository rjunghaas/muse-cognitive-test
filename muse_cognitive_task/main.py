"""
main.py — Session orchestrator for the cognitive EEG task battery.

Fixed session sequence (non-negotiable, FR-1):
    Metadata entry → Baseline (questionnaire + fixation) → N-Back → Reaction Time

Escape at any point triggers EarlyExit, which falls into the finally block
so partial data is always saved (NFR-4).
"""

import pygame
import sys
import json
import os
import datetime
from typing import Optional, Dict, Any

from config import SCREEN_WIDTH, SCREEN_HEIGHT, FULLSCREEN
from lsl_markers import create_marker_stream, Markers
from exceptions import EarlyExit


# ---------------------------------------------------------------------------
# Session phases
# ---------------------------------------------------------------------------

PHASE_METADATA  = "METADATA"
PHASE_BASELINE  = "BASELINE"
PHASE_NBACK     = "NBACK"
PHASE_RT        = "RT"
PHASE_DONE      = "DONE"

PHASE_SEQUENCE = [PHASE_METADATA, PHASE_BASELINE, PHASE_NBACK, PHASE_RT, PHASE_DONE]


# ---------------------------------------------------------------------------
# Colors and layout constants (fractions of screen height per NFR-2)
# ---------------------------------------------------------------------------

BLACK  = (  0,   0,   0)
WHITE  = (255, 255, 255)
GRAY   = (128, 128, 128)
LGRAY  = (200, 200, 200)
GREEN  = ( 60, 200,  60)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_session_id() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _render_centered(screen, surface, y_frac: float):
    """Blit surface horizontally centered at a fraction of screen height."""
    sw, sh = screen.get_size()
    rect = surface.get_rect(center=(sw // 2, int(sh * y_frac)))
    screen.blit(surface, rect)


def _render_text(screen, font, text: str, color, y_frac: float):
    surf = font.render(text, True, color)
    _render_centered(screen, surf, y_frac)


def _render_text_left(screen, font, text: str, color, x: int, y: int):
    surf = font.render(text, True, color)
    screen.blit(surf, (x, y))


# ---------------------------------------------------------------------------
# Metadata collection screen
# ---------------------------------------------------------------------------

def _collect_metadata(screen, clock, fonts) -> tuple[str, str]:
    """
    Display session ID and a notes text field.
    Returns (session_id, notes).
    Raises EarlyExit on Escape.
    """
    font_lg, font_md, font_sm = fonts
    session_id = _make_session_id()
    notes = ""
    sw, sh = screen.get_size()
    cursor_visible = True
    cursor_timer = 0

    while True:
        dt = clock.tick(60)
        cursor_timer += dt
        if cursor_timer >= 500:
            cursor_visible = not cursor_visible
            cursor_timer = 0

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                raise EarlyExit
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    raise EarlyExit
                elif event.key == pygame.K_RETURN:
                    return session_id, notes
                elif event.key == pygame.K_BACKSPACE:
                    notes = notes[:-1]
                else:
                    if event.unicode.isprintable() and len(notes) < 80:
                        notes += event.unicode

        screen.fill(BLACK)

        _render_text(screen, font_lg, "Cognitive Task Battery", WHITE, 0.12)
        _render_text(screen, font_sm, "─" * 52, GRAY, 0.19)

        _render_text(screen, font_md, "Session ID:", LGRAY, 0.27)
        _render_text(screen, font_md, session_id, WHITE, 0.32)

        _render_text(screen, font_md, "Notes (optional):", LGRAY, 0.44)

        # Notes input box
        box_w, box_h = int(sw * 0.55), int(sh * 0.07)
        box_x = (sw - box_w) // 2
        box_y = int(sh * 0.49)
        pygame.draw.rect(screen, GRAY, (box_x, box_y, box_w, box_h), 1)
        notes_surf = font_md.render(notes + ("|" if cursor_visible else " "), True, WHITE)
        screen.blit(notes_surf, (box_x + 10, box_y + int(box_h * 0.2)))

        _render_text(screen, font_sm, "Press  Enter  to begin  ·  Esc to quit", GRAY, 0.72)

        pygame.display.flip()


# ---------------------------------------------------------------------------
# Session data sidecar
# ---------------------------------------------------------------------------

def _write_sidecar(path: str, session_id: str, notes: str,
                   covariates: dict,
                   nback_stats: Optional[Dict[str, Any]],
                   rt_stats: Optional[Dict[str, Any]]) -> None:
    now = datetime.datetime.fromisoformat(session_id)
    data = {
        "session_id":       session_id,
        "timestamp":        now.isoformat(),
        "time_of_day_hour": now.hour,
        "covariates":       covariates,
        "nback_summary":    nback_stats,
        "rt_summary":       rt_stats,
        "notes":            notes,
    }
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


# ---------------------------------------------------------------------------
# Phase stubs (replaced by real modules once those are built)
# ---------------------------------------------------------------------------

def _stub_baseline(screen, clock, markers, log, fonts) -> dict:
    """Placeholder — returns empty covariates dict until baseline.py exists."""
    from baseline import run_baseline
    return run_baseline(screen, clock, markers, log, fonts)


def _stub_nback(screen, clock, markers, log, fonts) -> Dict[str, Any]:
    """Delegates to run_nback(); returns its stats dict (includes seed)."""
    from nback import run_nback
    return run_nback(screen, clock, markers, log, fonts)


def _stub_rt(screen, clock, markers, log, fonts) -> Dict[str, Any]:
    """Delegates to run_reaction_time(); returns its stats dict."""
    from reaction_time import run_reaction_time
    return run_reaction_time(screen, clock, markers, log, fonts)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def main() -> None:
    pygame.init()
    pygame.display.set_caption("Cognitive Task Battery")

    # Screen — fullscreen for real sessions, resizable window for development
    flags = pygame.FULLSCREEN if FULLSCREEN else pygame.RESIZABLE
    screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT), flags)

    clock = pygame.time.Clock()

    # Font sizes as fractions of screen height (NFR-2 portability)
    sh = screen.get_height()
    font_lg = pygame.font.SysFont("monospace", int(sh * 0.055))
    font_md = pygame.font.SysFont("monospace", int(sh * 0.033))
    font_sm = pygame.font.SysFont("monospace", int(sh * 0.023))
    fonts = (font_lg, font_md, font_sm)

    # LSL outlet — created once, shared across all phases
    markers = create_marker_stream()

    # Deferred imports to avoid circular issues at module load time
    from session_log import SessionLog
    log = SessionLog()

    # Output directory
    data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    os.makedirs(data_dir, exist_ok=True)

    # State
    session_id: str       = ""
    notes:      str       = ""
    covariates: dict      = {}
    nback_stats: Optional[Dict[str, Any]] = None
    rt_stats:    Optional[Dict[str, Any]] = None
    phase: str                            = PHASE_METADATA

    markers.push(Markers.SESSION_START)

    try:
        # ── Metadata ────────────────────────────────────────────────────────
        session_id, notes = _collect_metadata(screen, clock, fonts)
        phase = PHASE_BASELINE
        markers.push(Markers.phase_transition("BASELINE"))

        # ── Baseline (includes questionnaire) ───────────────────────────────
        covariates = _stub_baseline(screen, clock, markers, log, fonts)
        phase = PHASE_NBACK
        markers.push(Markers.phase_transition("NBACK"))

        # ── N-Back ──────────────────────────────────────────────────────────
        nback_stats = _stub_nback(screen, clock, markers, log, fonts)
        phase = PHASE_RT
        markers.push(Markers.phase_transition("RT"))

        # ── Reaction Time ────────────────────────────────────────────────────
        rt_stats = _stub_rt(screen, clock, markers, log, fonts)
        phase = PHASE_DONE
        markers.push(Markers.phase_transition("DONE"))

        # ── End screen ───────────────────────────────────────────────────────
        _show_end_screen(screen, clock, fonts, nback_stats, rt_stats)

    except EarlyExit:
        print(f"[session] Early exit during phase: {phase}")

    except Exception as e:
        # Surfaces ImportError (missing module), etc. — visible in the terminal
        # so silent exits are diagnosable without a debugger.
        import traceback
        print(f"[session] Unexpected error during phase '{phase}':")
        traceback.print_exc()

    finally:
        markers.push(Markers.SESSION_END)

        safe_id = session_id.replace(":", "-") if session_id else "interrupted"
        sidecar_path = os.path.join(data_dir, f"{safe_id}_session.json")
        trials_path  = os.path.join(data_dir, f"{safe_id}_trials.json")

        _write_sidecar(sidecar_path, session_id or _make_session_id(),
                       notes, covariates, nback_stats, rt_stats)
        log.save(trials_path)

        markers.close()
        pygame.quit()

    print(f"[session] Complete. Data in: {data_dir}")


# ---------------------------------------------------------------------------
# End screen
# ---------------------------------------------------------------------------

def _show_end_screen(screen, clock, fonts,
                     nback_stats: Optional[Dict[str, Any]],
                     rt_stats: Optional[Dict[str, Any]]) -> None:
    font_lg, font_md, font_sm = fonts

    # Build stat lines from whatever data is available
    stat_lines = []
    if nback_stats:
        acc = nback_stats.get("accuracy_pct")
        if acc is not None:
            stat_lines.append(f"N-Back accuracy:     {acc:.1f}%")
    if rt_stats:
        mean_rt = rt_stats.get("mean_rt_ms")
        if mean_rt is not None:
            stat_lines.append(f"Mean reaction time:  {mean_rt:.0f} ms")

    while True:
        clock.tick(60)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return
            if event.type == pygame.KEYDOWN:
                return

        screen.fill(BLACK)
        _render_text(screen, font_lg, "You have completed the Session.", WHITE, 0.28)
        _render_text(screen, font_md, "Data has been saved.",            LGRAY, 0.37)

        y_frac = 0.50
        for line in stat_lines:
            _render_text(screen, font_md, line, WHITE, y_frac)
            y_frac += 0.09

        _render_text(screen, font_sm, "Press any key to exit.", GRAY, y_frac + 0.06)
        pygame.display.flip()


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    main()

"""Shared exceptions used across all phase modules."""


class EarlyExit(Exception):
    """Raised by any phase or screen when the user presses Escape."""
    pass

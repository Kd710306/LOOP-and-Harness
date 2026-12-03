"""Injectable clock used by simulated tool delays."""

import time
from collections.abc import Callable


_sleep_impl: Callable[[float], None] = time.sleep
_monotonic_impl: Callable[[], float] = time.monotonic


def sleep(seconds: float) -> None:
    """Sleep for the requested duration using the configured implementation."""
    _sleep_impl(seconds)


def monotonic() -> float:
    """Return the configured monotonic clock value."""
    return _monotonic_impl()


def set_sleep_function(sleep_function: Callable[[float], None]) -> None:
    """Replace real sleeping, for example with a no-op in tests."""
    global _sleep_impl
    _sleep_impl = sleep_function


def reset_sleep_function() -> None:
    """Restore real time.sleep after an injected test clock."""
    set_sleep_function(time.sleep)


def set_monotonic_function(clock_function: Callable[[], float]) -> None:
    """Replace the monotonic clock, for example with a controllable test clock."""
    global _monotonic_impl
    _monotonic_impl = clock_function


def reset_monotonic_function() -> None:
    """Restore the real monotonic clock after a test clock is injected."""
    set_monotonic_function(time.monotonic)

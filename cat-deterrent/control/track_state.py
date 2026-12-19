"""High-level tracker phases (search vs lock-on)."""

from __future__ import annotations

from enum import Enum


class TrackPhase(str, Enum):
    """Visible state machine for aim / search."""

    TRACKING = "tracking"
    COASTING = "coasting"
    SEARCHING = "searching"
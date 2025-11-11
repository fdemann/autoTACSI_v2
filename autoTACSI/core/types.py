# autoTACSI/core/types.py
"""Data structures for microbot navigation."""
from dataclasses import dataclass
import numpy as np
import time
from typing import Optional, Tuple


@dataclass
class Position:
    """2D position in image coordinates."""
    x: float
    y: float

    def to_array(self) -> np.ndarray:
        return np.array([self.x, self.y])

    def distance_to(self, other: 'Position') -> float:
        return np.sqrt((self.x - other.x)**2 + (self.y - other.y)**2)


@dataclass
class Microbot:
    """Detected microbot with position and radius (single-frame detection result)."""
    position: Position
    radius: float
    confidence: float = 1.0

    def contains_point(self, point: Position) -> bool:
        """Check if point is inside microbot."""
        return self.position.distance_to(point) <= self.radius


class TrackedMicrobot:
    """
    Persistent microbot tracked across frames with state.

    Phase 1: Simple wrapper around detection results
    Phase 2: Will add full frame-to-frame tracking via MicrobotTracker

    TODO: Design Confusion - Needs Review Before Phase 2
    ----------------------------------------------------
    Current implementation manually copies attributes (position, radius, confidence)
    from Microbot to TrackedMicrobot. This creates maintenance burden and duplication.

    Three potential solutions:
    1. Inheritance: TrackedMicrobot(Microbot) - clean but dataclass complications
    2. Composition with properties: Store _detection, expose via @property - cleaner
    3. Keep current manual copying - simple but duplicative

    Decision deferred until Phase 2 multi-bot tracking implementation.
    For now: Keep working single-bot mode, accept technical debt.
    """

    def __init__(self, bot_id: int, detection: Microbot, target: Optional[Position] = None):
        """
        Initialize tracked microbot.

        Args:
            bot_id: Unique identifier for this microbot
            detection: Current frame detection result
            target: Target position for this microbot (optional)
        """
        # Identity
        self.id = bot_id

        # Current state (from detection)
        self.position = detection.position
        self.radius = detection.radius
        self.confidence = detection.confidence

        # Control state
        self.target = target
        self.stimulation_point = None  # Pixel coordinates (x, y)
        self.stimulation_voltage = None  # Galvo voltage (vx, vy)
        self.enabled_for_stimulation = True

        # Timing
        self.last_updated = time.time()
        self.frame_number = 0

    def update(self, detection: Microbot, frame_number: int):
        """
        Update microbot state with new detection.

        Args:
            detection: New detection result
            frame_number: Current frame number
        """
        self.position = detection.position
        self.radius = detection.radius
        self.confidence = detection.confidence
        self.last_updated = time.time()
        self.frame_number = frame_number

    def distance_to_target(self) -> float:
        """Calculate distance from current position to target."""
        if self.target is None:
            return float('inf')
        return self.position.distance_to(self.target)

    def __repr__(self):
        return (f"TrackedMicrobot(id={self.id}, pos=({self.position.x:.1f}, {self.position.y:.1f}), "
                f"target={self.target}, stim_enabled={self.enabled_for_stimulation})")

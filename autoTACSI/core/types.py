# autoTACSI/core/types.py
"""Data structures for microbot navigation."""
from dataclasses import dataclass
import numpy as np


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
    """Detected microbot with position and radius."""
    center: Position
    radius: float
    confidence: float = 1.0
    
    def contains_point(self, point: Position) -> bool:
        """Check if point is inside microbot."""
        return self.center.distance_to(point) <= self.radius

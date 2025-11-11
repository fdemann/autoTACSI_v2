# autoTACSI/core/controller.py
"""Calculate laser stimulation points for microbot control."""
import numpy as np
from typing import Optional, List, Union
from .types import Position, Microbot, TrackedMicrobot


class StimulationController:
    """Calculates optimal laser stimulation points."""

    def __init__(self,
                 safety_margin: float = 0.9,
                 min_distance: float = 5.0):
        """Initialize controller with safety parameters."""
        self.safety_margin = safety_margin
        self.min_distance = min_distance

    def _get_position(self, microbot: Union[Microbot, TrackedMicrobot]) -> Position:
        """Extract position from either Microbot or TrackedMicrobot."""
        # TrackedMicrobot has .position, Microbot has .center
        return getattr(microbot, 'position', getattr(microbot, 'center'))

    def calculate_stimulation_point(self,
                                   microbot: Union[Microbot, TrackedMicrobot],
                                   target: Position) -> Optional[Position]:
        """
        Calculate where to point laser to move microbot toward target.

        Args:
            microbot: Either Microbot (has .center) or TrackedMicrobot (has .position)
            target: Target position

        Returns:
            Stimulation point position, or None if too close
        """
        bot_pos = self._get_position(microbot)
        distance = bot_pos.distance_to(target)
        if distance < self.min_distance:
            return None

        # Direction from target to microbot (opposite of movement)
        direction = np.array([
            bot_pos.x - target.x,
            bot_pos.y - target.y
        ])
        direction = direction / np.linalg.norm(direction)

        # Stimulation point on far edge
        stim_offset = direction * microbot.radius * self.safety_margin
        stim_point = Position(
            x=bot_pos.x + stim_offset[0],
            y=bot_pos.y + stim_offset[1]
        )

        return stim_point
    
    def calculate_trajectory(self,
                           microbot: Union[Microbot, TrackedMicrobot],
                           waypoints: List[Position],
                           spacing: float = 10.0) -> List[Position]:
        """
        Calculate intermediate targets along a path.

        Args:
            microbot: Either Microbot (has .center) or TrackedMicrobot (has .position)
            waypoints: List of waypoint positions
            spacing: Distance between intermediate points

        Returns:
            List of positions forming the trajectory
        """
        if not waypoints:
            return []

        trajectory = []
        current = self._get_position(microbot)

        for waypoint in waypoints:
            distance = current.distance_to(waypoint)
            if distance > spacing:
                num_points = int(distance / spacing)
                for i in range(1, num_points + 1):
                    t = i / (num_points + 1)
                    intermediate = Position(
                        x=current.x + t * (waypoint.x - current.x),
                        y=current.y + t * (waypoint.y - current.y)
                    )
                    trajectory.append(intermediate)

            trajectory.append(waypoint)
            current = waypoint

        return trajectory

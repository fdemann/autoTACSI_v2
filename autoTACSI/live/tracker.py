"""
MicrobotTracker - Multi-bot tracking across frames.

TODO: Implement when multi-bot support needed (Phase 2)

Current Status: STUB - Not yet implemented
Phase 1: Using simple single-bot mode in DetectionCoordinator
Phase 2: Will implement full tracking with nearest-neighbor matching

Design notes for future implementation:
- Track multiple microbots across frames
- Match detections to existing tracks (nearest neighbor or Hungarian algorithm)
- Handle new bots (initialize new tracks)
- Handle lost bots (cleanup stale tracks)
- Maintain position history for each bot
- Support per-bot targets and stimulation settings
"""
from typing import List, Tuple, Dict
from autoTACSI.core import Microbot, TrackedMicrobot


class MicrobotTracker:
    """
    Track multiple microbots across frames.

    Phase 2 Features (to be implemented):
    - Frame-to-frame association of detections
    - Track initialization and cleanup
    - Position history maintenance
    - Velocity estimation
    - Lost track detection
    """

    def __init__(self, max_distance: float = 50.0, max_frames_missing: int = 5):
        """
        Initialize microbot tracker.

        Args:
            max_distance: Maximum pixel distance for matching detection to track
            max_frames_missing: Maximum frames a bot can be missing before removing track
        """
        self.max_distance = max_distance
        self.max_frames_missing = max_frames_missing

        # Tracking state
        self.tracked_bots: Dict[int, TrackedMicrobot] = {}
        self.next_id = 1
        self.frame_number = 0

    def update(self, detections: List[Microbot]) -> List[TrackedMicrobot]:
        """
        Update tracker with new frame detections.

        TODO: Implement full tracking logic

        Args:
            detections: List of microbot detections from current frame

        Returns:
            List of tracked microbots with updated positions

        Raises:
            NotImplementedError: Phase 2 feature not yet implemented
        """
        raise NotImplementedError(
            "MicrobotTracker not yet implemented (Phase 2 feature).\n"
            "Current system uses single-bot mode in DetectionCoordinator.\n"
            "To use: Implement tracking logic here, then update DetectionCoordinator."
        )

    def _match_detections(
        self, detections: List[Microbot]
    ) -> Tuple[Dict[int, Microbot], List[Microbot]]:
        """
        Match detections to existing tracks.

        TODO: Implement matching algorithm (nearest neighbor or Hungarian)

        Args:
            detections: Current frame detections

        Returns:
            Tuple of (matched_dict, unmatched_detections)
            - matched_dict: {bot_id: detection}
            - unmatched_detections: List of detections not matched to any track
        """
        raise NotImplementedError("Phase 2 feature")

    def _cleanup_lost_bots(self):
        """
        Remove tracks that haven't been updated recently.

        TODO: Implement track cleanup logic
        """
        raise NotImplementedError("Phase 2 feature")

    def get_bot(self, bot_id: int) -> TrackedMicrobot:
        """
        Get specific bot by ID.

        Args:
            bot_id: Bot identifier

        Returns:
            TrackedMicrobot or None if not found
        """
        return self.tracked_bots.get(bot_id)

    def get_all_bots(self) -> List[TrackedMicrobot]:
        """
        Get all currently tracked bots.

        Returns:
            List of all tracked microbots
        """
        return list(self.tracked_bots.values())


# Example implementation sketch for Phase 2:
"""
def update(self, detections: List[Microbot]) -> List[TrackedMicrobot]:
    self.frame_number += 1

    # 1. Match detections to existing tracks
    matched, unmatched = self._match_detections(detections)

    # 2. Update matched tracks
    for bot_id, detection in matched.items():
        self.tracked_bots[bot_id].update(detection, self.frame_number)

    # 3. Initialize new tracks for unmatched detections
    for detection in unmatched:
        new_bot = TrackedMicrobot(self.next_id, detection)
        self.tracked_bots[self.next_id] = new_bot
        self.next_id += 1

    # 4. Cleanup lost tracks
    self._cleanup_lost_bots()

    return self.get_all_bots()

def _match_detections(self, detections):
    # Simple nearest-neighbor greedy matching
    matched = {}
    unmatched = []
    available_bots = set(self.tracked_bots.keys())

    for detection in detections:
        best_bot_id = None
        best_distance = self.max_distance

        for bot_id in available_bots:
            bot = self.tracked_bots[bot_id]
            distance = detection.center.distance_to(bot.position)
            if distance < best_distance:
                best_distance = distance
                best_bot_id = bot_id

        if best_bot_id is not None:
            matched[best_bot_id] = detection
            available_bots.remove(best_bot_id)
        else:
            unmatched.append(detection)

    return matched, unmatched

def _cleanup_lost_bots(self):
    lost_ids = [
        bot_id for bot_id, bot in self.tracked_bots.items()
        if (self.frame_number - bot.frame_number) > self.max_frames_missing
    ]
    for bot_id in lost_ids:
        del self.tracked_bots[bot_id]
"""

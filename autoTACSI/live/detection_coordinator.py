"""
DetectionCoordinator - Manages image monitoring and microbot detection.

Responsibilities:
- Monitors folder for new images via FileWatcher
- Detects microbots in each image
- Calculates stimulation points
- Updates MasterCoordinator with results
- Does NOT perform stimulation (that's StimulationCoordinator's job)
"""
from pathlib import Path
from typing import List, Callable, Optional
import numpy as np

from autoTACSI.core import MicrobotDetector, StimulationController, Position, TrackedMicrobot
from autoTACSI.calibration import GalvoTransform
from autoTACSI.utils.image_io import load_image_with_cleanup
from autoTACSI.live import FileWatcher


class DetectionCoordinator:
    """
    Coordinates detection pipeline: image monitoring → detection → calculation.

    Phase 1: Single-bot mode (takes first detection only)
    Phase 2: Multi-bot tracking (will use MicrobotTracker)
    """

    def __init__(
        self,
        detector: MicrobotDetector,
        controller: StimulationController,
        calibration: GalvoTransform,
        target: Position,
        update_callback: Callable[[List[TrackedMicrobot], np.ndarray], None],
        delete_images_after_use: bool = True
    ):
        """
        Initialize detection coordinator.

        Args:
            detector: MicrobotDetector instance
            controller: StimulationController instance (for calculating stim points)
            calibration: GalvoTransform for pixel→voltage conversion
            target: Target position (global for all bots)
            update_callback: Function to call with results (tracked_bots, image)
            delete_images_after_use: If True, delete images after loading
        """
        self.detector = detector
        self.controller = controller
        self.calibration = calibration
        self.target = target
        self.update_callback = update_callback
        self.delete_images_after_use = delete_images_after_use

        # FileWatcher (created on start)
        self.file_watcher = None

        # State
        self.running = False
        self.frame_count = 0

    def start(self, folder: str, pattern: str = "*.tif"):
        """
        Start monitoring folder for new images.

        Args:
            folder: Folder to monitor
            pattern: File pattern to watch (default: *.tif)
        """
        if self.running:
            print("DetectionCoordinator: Already running")
            return

        self.running = True
        self.frame_count = 0

        # Create and start FileWatcher
        self.file_watcher = FileWatcher(
            folder=folder,
            callback=self.on_new_image,
            pattern=pattern,
            skip_existing=True,
            recursive=True
        )
        self.file_watcher.start()
        print(f"DetectionCoordinator: Started monitoring {folder}")

    def stop(self):
        """Stop monitoring folder."""
        if not self.running:
            return

        self.running = False

        if self.file_watcher:
            self.file_watcher.stop()
            self.file_watcher = None

        print(f"DetectionCoordinator: Stopped (processed {self.frame_count} frames)")

    def on_new_image(self, image_path: str):
        """
        Called by FileWatcher when new image detected.

        Args:
            image_path: Path to new image file
        """
        if not self.running:
            return

        self.frame_count += 1

        try:
            # 1. Load image (and optionally delete)
            image = load_image_with_cleanup(
                image_path,
                delete_after=self.delete_images_after_use
            )

            if image is None:
                print(f"DetectionCoordinator: Failed to load image {image_path}")
                self.update_callback([], None)
                return

            # 2. Detect microbots (returns List[Microbot])
            detections = self.detector.detect(image)

            # 3. Phase 1: Simple single-bot mode - take first detection only
            tracked_bots = self._process_detections_single_bot(detections)

            # 4. For each tracked bot: calculate stimulation point
            for bot in tracked_bots:
                if bot.target is not None:
                    # Calculate where to stimulate (pixel coordinates)
                    stim_pixel = self.controller.calculate_stimulation_point(
                        bot, bot.target
                    )

                    if stim_pixel is not None:
                        # Store pixel coordinates
                        bot.stimulation_point = stim_pixel

                        # Convert to galvo voltage
                        bot.stimulation_voltage = self.calibration.pixel_to_voltage(stim_pixel)

            # 5. Update master coordinator with results
            self.update_callback(tracked_bots, image)

        except Exception as e:
            print(f"DetectionCoordinator: Error processing frame {self.frame_count}: {e}")
            self.update_callback([], None)

    def _process_detections_single_bot(self, detections: List) -> List[TrackedMicrobot]:
        """
        Phase 1: Simple single-bot processing (take first detection only).

        Phase 2: This will be replaced with MicrobotTracker for multi-bot support.

        Args:
            detections: List[Microbot] from detector

        Returns:
            List[TrackedMicrobot] (length 0 or 1 in Phase 1)
        """
        if not detections:
            return []

        # Take first detection and wrap in TrackedMicrobot
        bot = TrackedMicrobot(
            bot_id=1,  # Always ID=1 in single-bot mode
            detection=detections[0],
            target=self.target
        )
        bot.frame_number = self.frame_count

        return [bot]

    def get_stats(self) -> dict:
        """Get current statistics."""
        return {
            'running': self.running,
            'frame_count': self.frame_count
        }

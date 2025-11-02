"""
DetectionCoordinator - Manages image monitoring and microbot detection.

Responsibilities:
- Monitors folder for new images via FileWatcher
- Detects microbots in each image
- Calculates stimulation points
- Updates MasterCoordinator with results
- Does NOT perform stimulation (that's StimulationCoordinator's job)
- Supports dual-channel mode (fluorescence + brightfield)
"""
from pathlib import Path
from typing import List, Callable, Optional, Tuple, Dict
import numpy as np
import cv2

from autoTACSI.core import MicrobotDetector, StimulationController, Position, TrackedMicrobot
from autoTACSI.calibration import GalvoTransform
from autoTACSI.utils.image_io import load_image_with_cleanup
from autoTACSI.live import FileWatcher
from autoTACSI.live.image_pair_buffer import ImagePairBuffer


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
        update_callback: Callable,
        delete_images_after_use: bool = True,
        dual_channel: bool = False,
        provide_threshold: bool = False
    ):
        """
        Initialize detection coordinator.

        Args:
            detector: MicrobotDetector instance
            controller: StimulationController instance (for calculating stim points)
            calibration: GalvoTransform for pixel→voltage conversion
            target: Target position (global for all bots)
            update_callback: Function to call with results
                Single channel: callback(tracked_bots, fluor_img, threshold_img)
                Dual channel: callback(tracked_bots, fluor_img, bf_img, threshold_img)
            delete_images_after_use: If True, delete images after loading
            dual_channel: If True, expect paired _c1/_c2 images
            provide_threshold: If True, generate threshold image for tuning
        """
        self.detector = detector
        self.controller = controller
        self.calibration = calibration
        self.target = target
        self.update_callback = update_callback
        self.delete_images_after_use = delete_images_after_use
        self.dual_channel = dual_channel
        self.provide_threshold = provide_threshold

        # FileWatcher (created on start)
        self.file_watcher = None

        # ImagePairBuffer (for dual channel mode)
        self.pair_buffer = None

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

        if self.dual_channel:
            # Dual channel mode: use ImagePairBuffer
            self.pair_buffer = ImagePairBuffer(
                callback=self.on_image_pair,
                timeout=5.0
            )

            # FileWatcher feeds into pair buffer
            self.file_watcher = FileWatcher(
                folder=folder,
                callback=self.pair_buffer.add_image,  # Feed to pair buffer
                pattern=pattern,
                skip_existing=True,
                recursive=True
            )
            print(f"DetectionCoordinator: Started monitoring {folder} (dual-channel mode)")
        else:
            # Single channel mode: direct callback
            self.file_watcher = FileWatcher(
                folder=folder,
                callback=self.on_new_image,
                pattern=pattern,
                skip_existing=True,
                recursive=True
            )
            print(f"DetectionCoordinator: Started monitoring {folder} (single-channel mode)")

        self.file_watcher.start()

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
        Called by FileWatcher when new image detected (single-channel mode).

        Args:
            image_path: Path to new image file
        """
        if not self.running:
            return

        self.frame_count += 1

        try:
            # 1. Load image (and optionally delete)
            fluor_img = load_image_with_cleanup(
                image_path,
                delete_after=self.delete_images_after_use
            )

            if fluor_img is None:
                print(f"DetectionCoordinator: Failed to load image {image_path}")
                self.update_callback([], None, None)
                return

            # 2. Detect microbots (returns List[Microbot])
            detections = self.detector.detect(fluor_img)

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

            # 5. Generate threshold image if requested
            threshold_img = None
            if self.provide_threshold:
                threshold_img = self._generate_threshold_image(fluor_img)

            # 6. Update master coordinator with results (single channel)
            self.update_callback(tracked_bots, fluor_img, threshold_img)

        except Exception as e:
            print(f"DetectionCoordinator: Error processing frame {self.frame_count}: {e}")
            self.update_callback([], None, None)

    def on_image_pair(self, fluor_path: str, bf_path: str):
        """
        Called by ImagePairBuffer when paired images ready (dual-channel mode).

        Args:
            fluor_path: Path to fluorescence image (_c1)
            bf_path: Path to brightfield image (_c2)
        """
        if not self.running:
            return

        self.frame_count += 1

        try:
            # 1. Load both images
            fluor_img = load_image_with_cleanup(
                fluor_path,
                delete_after=self.delete_images_after_use
            )
            bf_img = load_image_with_cleanup(
                bf_path,
                delete_after=self.delete_images_after_use
            )

            if fluor_img is None or bf_img is None:
                print(f"DetectionCoordinator: Failed to load image pair")
                self.update_callback([], None, None, None)
                return

            # 2. Detect microbots on FLUORESCENCE only
            detections = self.detector.detect(fluor_img)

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

            # 5. Generate threshold image if requested
            threshold_img = None
            if self.provide_threshold:
                threshold_img = self._generate_threshold_image(fluor_img)

            # 6. Update master coordinator with results (dual channel)
            self.update_callback(tracked_bots, fluor_img, bf_img, threshold_img)

        except Exception as e:
            print(f"DetectionCoordinator: Error processing frame {self.frame_count}: {e}")
            self.update_callback([], None, None, None)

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

    def _generate_threshold_image(self, image: np.ndarray) -> np.ndarray:
        """
        Generate binary threshold image for parameter tuning visualization.

        Uses the detector's thresholding method (if contour detection).

        Args:
            image: Input image (8-bit grayscale)

        Returns:
            Binary threshold image (0 or 255)
        """
        # Ensure 8-bit
        if image.dtype != np.uint8:
            if image.max() <= 1.0:
                image = (image * 255).astype(np.uint8)
            else:
                image = image.astype(np.uint8)

        # Check detector method
        if self.detector.method == 'contour':
            # Use detector's threshold settings
            threshold_value = self.detector.threshold_value

            if threshold_value == 'auto' or threshold_value is None:
                # Use Otsu's method
                threshold_value, binary = cv2.threshold(
                    image, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
                )
            else:
                # Use specified threshold
                _, binary = cv2.threshold(
                    image, threshold_value, 255, cv2.THRESH_BINARY
                )

            return binary
        else:
            # For blob or hough methods, use simple Otsu thresholding
            _, binary = cv2.threshold(
                image, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
            )
            return binary

    def get_stats(self) -> dict:
        """Get current statistics."""
        stats = {
            'running': self.running,
            'frame_count': self.frame_count
        }

        # Add pair buffer stats if in dual channel mode
        if self.dual_channel and self.pair_buffer:
            stats['pair_buffer'] = self.pair_buffer.get_stats()

        return stats

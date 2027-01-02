"""
MasterCoordinator - Central state machine and orchestration.

Responsibilities:
- Holds current system state (tracked bots, current image, etc.)
- Owns and orchestrates sub-coordinators (detection, stimulation)
- Validates state transitions (e.g., can't stimulate without detection)
- Provides public API for control
- Thread-safe state updates

ARCHITECTURE NOTE:
This is a PURE ORCHESTRATOR - no hardware concerns!
- DetectionCoordinator: Image monitoring + detection (no hardware)
- StimulationCoordinator: Timer-based stimulation + OWNS galvo hardware
- MasterCoordinator: State machine + orchestration (no hardware)

This completes the separation of concerns from the original architecture
refactoring (commit b0b4777), where hardware ownership moved to the actual user.
"""
import threading
from typing import List, Optional
from pathlib import Path
import numpy as np
from datetime import datetime

from autoTACSI.core import (
    MicrobotDetector,
    StimulationController,
    Position,
    TrackedMicrobot
)
from autoTACSI.calibration import GalvoTransform
from autoTACSI.live.detection_coordinator import DetectionCoordinator
from autoTACSI.live.stimulation_coordinator import StimulationCoordinator


class MasterCoordinator:
    """
    Master coordinator - orchestrates detection and stimulation.

    Architecture:
    - DetectionCoordinator: Monitors images, detects bots, calculates stim points
    - StimulationCoordinator: Timer-based stimulation
    - MasterCoordinator: State machine, holds current results

    Key features:
    - Decoupled detection and stimulation
    - Thread-safe state updates
    - Validation of state transitions
    - Public API for control
    """

    def __init__(
        self,
        detector: MicrobotDetector,
        controller: StimulationController,
        calibration: GalvoTransform,
        target: Position,
        hardware_config: dict,
        log_folder: Optional[str] = None,
        enable_logging: bool = True,
        delete_images_after_use: bool = True,
        stim_interval: float = 2.0,
        stim_duration: int = 100,
        stim_mode: str = 'single',
        stim_power_percent: float = 2.0,
        viewer = None,
        dual_channel: bool = False,
        provide_threshold: bool = False
    ):
        """
        Initialize master coordinator.

        Args:
            detector: MicrobotDetector instance
            controller: StimulationController instance
            calibration: GalvoTransform for pixel↔voltage conversion
            target: Target position for microbots
            hardware_config: Dict with 'device' and 'simulated' keys.
                           Example: {'device': 'Dev1', 'simulated': False}
                           Passed to StimulationCoordinator for galvo creation.
            log_folder: Where to save logs (optional)
            enable_logging: Whether to print log messages
            delete_images_after_use: If True, delete images after loading
            stim_interval: Stimulation interval in seconds (default: 2.0)
            stim_duration: Laser pulse duration in ms (default: 100)
            stim_mode: 'single' or 'sequential' (default: 'single')
            stim_power_percent: Laser power as percentage 0-100 (default: 2.0%)
            viewer: LiveImageViewer instance (optional)
            dual_channel: If True, expect paired _c1/_c2 images
            provide_threshold: If True, generate threshold image for tuning
        """
        # Components (for creating sub-coordinators)
        self.detector = detector
        self.controller = controller
        self.calibration = calibration
        self.target = target
        self.log_folder = Path(log_folder) if log_folder else None
        self.enable_logging = enable_logging
        self.delete_images_after_use = delete_images_after_use
        self.viewer = viewer
        self.dual_channel = dual_channel

        # Current state (shared between threads)
        # Reentrant: a signal handler can interrupt the thread holding it
        self.state_lock = threading.RLock()
        self.tracked_bots = []  # List[TrackedMicrobot]
        self.current_fluor_img = None  # Fluorescence image (for viewer)
        self.current_bf_img = None  # Brightfield image (for viewer, dual channel only)
        self.current_threshold_img = None  # Threshold image (for tuning)

        # State flags
        self.detection_running = False
        self.stimulation_running = False

        # Sub-coordinators (created but not started)
        self.detection_coord = DetectionCoordinator(
            detector=detector,
            controller=controller,
            calibration=calibration,
            target=target,
            update_callback=self._on_detection_update,
            delete_images_after_use=delete_images_after_use,
            dual_channel=dual_channel,
            provide_threshold=provide_threshold
        )

        # StimulationCoordinator now creates and owns the galvo!
        self.stim_coord = StimulationCoordinator(
            get_bots_callback=self._get_tracked_bots,
            hardware_config=hardware_config,  # ← Pass to stim coordinator
            interval=stim_interval,
            duration=stim_duration,
            mode=stim_mode,
            power_percent=stim_power_percent
        )

        # Logging
        if self.log_folder:
            self.log_folder.mkdir(parents=True, exist_ok=True)

    # ==================== Public API ====================

    def start_detection(self, folder: str, pattern: str = "*.tif"):
        """
        Start image monitoring and detection.

        Args:
            folder: Folder to monitor for new images
            pattern: File pattern to watch (default: *.tif)
        """
        with self.state_lock:
            if self.detection_running:
                self._log("Detection already running")
                return

            self.detection_coord.start(folder, pattern)
            self.detection_running = True
            self._log(f"Started detection on folder: {folder}")

    def stop_detection(self):
        """Stop image monitoring and detection."""
        # Stop stimulation first if running
        if self.stimulation_running:
            self._log("Stopping stimulation before stopping detection")
            self.stop_stimulation()

        with self.state_lock:
            if not self.detection_running:
                self._log("Detection not running")
                return

            self.detection_coord.stop()
            self.detection_running = False
            self._log("Stopped detection")

    def start_stimulation(self):
        """Start periodic stimulation."""
        with self.state_lock:
            if not self.detection_running:
                raise ValueError("Cannot start stimulation: detection not running")

            if self.stimulation_running:
                self._log("Stimulation already running")
                return

            self.stim_coord.start()
            self.stimulation_running = True
            self._log("Started stimulation")

    def stop_stimulation(self):
        """Stop periodic stimulation."""
        with self.state_lock:
            if not self.stimulation_running:
                self._log("Stimulation not running")
                return
            self.stimulation_running = False

        # Outside the lock: the stimulation thread needs it to finish its cycle
        self.stim_coord.stop()
        self._log("Stopped stimulation")

    def emergency_stop(self):
        """Laser off immediately and no further output. Safe from signal handlers."""
        self.stim_coord.emergency_stop()

    def shutdown(self):
        """
        Shutdown everything cleanly.

        Orchestrates shutdown of sub-coordinators. StimulationCoordinator
        handles its own galvo cleanup.
        """
        self._log("Shutting down MasterCoordinator...")

        # Laser first, so nothing that hangs or fails later can leave it on
        if self.stimulation_running:
            self.stop_stimulation()
        self.stim_coord.shutdown()  # closes galvo if owned

        if self.detection_running:
            self.stop_detection()

        self._log("Shutdown complete")

    # ==================== State Access ====================

    def get_tracked_bots(self) -> List[TrackedMicrobot]:
        """
        Get current tracked bots (thread-safe).

        Returns:
            List of currently tracked microbots
        """
        with self.state_lock:
            return self.tracked_bots.copy()

    def get_current_image(self) -> Optional[np.ndarray]:
        """
        Get current image (thread-safe).

        Returns:
            Current image or None
        """
        with self.state_lock:
            return self.current_image

    def get_state(self) -> dict:
        """
        Get current system state.

        Returns:
            Dictionary with current state
        """
        with self.state_lock:
            detection_stats = self.detection_coord.get_stats()
            stim_stats = self.stim_coord.get_stats()

            return {
                'detection_running': self.detection_running,
                'stimulation_running': self.stimulation_running,
                'num_tracked_bots': len(self.tracked_bots),
                'detection_stats': detection_stats,
                'stim_stats': stim_stats
            }

    # ==================== Configuration ====================

    def set_target(self, target: Position):
        """
        Update target position.

        Args:
            target: New target position
        """
        with self.state_lock:
            self.target = target
            self.detection_coord.target = target
            self._log(f"Updated target to ({target.x}, {target.y})")

    def set_stim_interval(self, interval: float):
        """
        Update stimulation interval.

        Args:
            interval: New interval in seconds
        """
        self.stim_coord.set_interval(interval)
        self._log(f"Updated stim interval to {interval}s")

    def set_stim_duration(self, duration: int):
        """
        Update stimulation duration.

        Args:
            duration: New duration in milliseconds
        """
        self.stim_coord.set_duration(duration)
        self._log(f"Updated stim duration to {duration}ms")

    def set_stim_power(self, power_percent: float):
        """
        Update laser power.

        Args:
            power_percent: New power as percentage (0-100)
        """
        self.stim_coord.set_power_percent(power_percent)
        self._log(f"Updated stim power to {power_percent:.1f}%")

    def set_stim_mode(self, mode: str):
        """
        Update stimulation mode.

        Args:
            mode: 'single' or 'sequential'
        """
        self.stim_coord.set_mode(mode)
        self._log(f"Updated stim mode to {mode}")

    # ==================== Callbacks (from sub-coordinators) ====================

    def _on_detection_update(self, tracked_bots: List[TrackedMicrobot], *images):
        """
        Called by DetectionCoordinator when new detection results available.

        Args:
            tracked_bots: List of tracked microbots
            *images: Variable args for images
                Single channel: fluor_img, threshold_img
                Dual channel: fluor_img, bf_img, threshold_img
        """
        with self.state_lock:
            self.tracked_bots = tracked_bots

            # Parse images based on mode
            if self.dual_channel:
                # Dual channel: fluor, bf, threshold
                self.current_fluor_img = images[0] if len(images) > 0 else None
                self.current_bf_img = images[1] if len(images) > 1 else None
                self.current_threshold_img = images[2] if len(images) > 2 else None
            else:
                # Single channel: fluor, threshold
                self.current_fluor_img = images[0] if len(images) > 0 else None
                self.current_bf_img = None
                self.current_threshold_img = images[1] if len(images) > 1 else None

            # Log detection results
            if tracked_bots:
                for bot in tracked_bots:
                    self._log(
                        f"Frame {self.detection_coord.frame_count}: "
                        f"Bot {bot.id} at ({bot.position.x:.1f}, {bot.position.y:.1f}), "
                        f"stim_voltage={bot.stimulation_voltage}"
                    )
            else:
                self._log(f"Frame {self.detection_coord.frame_count}: No bots detected")

            # Optional: Save to log file
            if self.log_folder:
                self._save_log_entry(tracked_bots)

            # Notify viewer
            if self.viewer and self.current_fluor_img is not None:
                if self.dual_channel and self.current_bf_img is not None:
                    # Dual channel mode
                    self.viewer.update(
                        self.current_fluor_img,
                        self.current_bf_img,
                        self.current_threshold_img,
                        tracked_bots,
                        self.target
                    )
                else:
                    # Single channel mode (show fluor twice or just once)
                    self.viewer.update(
                        self.current_fluor_img,
                        self.current_fluor_img,  # Show same image twice for now
                        self.current_threshold_img,
                        tracked_bots,
                        self.target
                    )

    def _get_tracked_bots(self) -> List[TrackedMicrobot]:
        """
        Called by StimulationCoordinator to get current tracked bots.

        Returns:
            List of tracked microbots
        """
        with self.state_lock:
            return self.tracked_bots.copy()

    # ==================== Logging ====================

    def _log(self, message: str):
        """Print log message if logging enabled."""
        if self.enable_logging:
            timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            print(f"[{timestamp}] MasterCoordinator: {message}")

    def _save_log_entry(self, tracked_bots: List[TrackedMicrobot]):
        """Save detection results to log file."""
        if not self.log_folder:
            return

        try:
            log_file = self.log_folder / "detection_log.csv"

            # Create header if file doesn't exist
            if not log_file.exists():
                with open(log_file, 'w') as f:
                    f.write("timestamp,frame,bot_id,pos_x,pos_y,target_x,target_y,"
                           "stim_pixel_x,stim_pixel_y,stim_voltage_x,stim_voltage_y\n")

            # Append entries for each bot
            with open(log_file, 'a') as f:
                timestamp = datetime.now().isoformat()
                frame = self.detection_coord.frame_count

                for bot in tracked_bots:
                    target_x = bot.target.x if bot.target else ""
                    target_y = bot.target.y if bot.target else ""
                    stim_px = bot.stimulation_point[0] if bot.stimulation_point else ""
                    stim_py = bot.stimulation_point[1] if bot.stimulation_point else ""
                    stim_vx = f"{bot.stimulation_voltage[0]:.4f}" if bot.stimulation_voltage else ""
                    stim_vy = f"{bot.stimulation_voltage[1]:.4f}" if bot.stimulation_voltage else ""

                    f.write(f"{timestamp},{frame},{bot.id},{bot.position.x:.2f},{bot.position.y:.2f},"
                           f"{target_x},{target_y},{stim_px},{stim_py},{stim_vx},{stim_vy}\n")

        except Exception as e:
            self._log(f"Error saving log entry: {e}")

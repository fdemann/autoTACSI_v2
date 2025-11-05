#!/usr/bin/env python3
"""
AutoTACSI Main Application

This is the main entry point for the autoTACSI application.
It shows a startup window where users can configure folders,
detect hardware, run calibration, and launch the live detection viewer.

Usage:
    python scripts/run_autotacsi.py

Features:
- Startup menu for configuration
- Hardware detection (NI-DAQ)
- Folder selection (watch folder, output folder)
- Laser calibration workflow
- Load existing calibration files
- Launch live detection viewer

The application flow:
1. Show startup window
2. User configures folders and calibration
3. User clicks "Start Detection"
4. Main viewer window opens with live detection
"""

import sys
import signal
from pathlib import Path

from PySide6.QtWidgets import QApplication

from autoTACSI.core import MicrobotDetector, StimulationController, Position
from autoTACSI.hardware import GalvoController, GalvoControllerSimulated
from autoTACSI.calibration import GalvoTransform
from autoTACSI.live import MasterCoordinator
from autoTACSI.gui import LiveImageViewer, StartupWindow


class AutoTACSIApplication:
    """Main application controller."""

    def __init__(self):
        self.app = QApplication(sys.argv)
        self.startup_window = None
        self.viewer = None
        self.coordinator = None
        self.galvo = None

        # Default detection parameters
        self.detection_params = {
            'method': 'contour',
            'min_radius': 15,
            'max_radius': 50,
            'threshold': 127,
            'circularity': 0.5
        }

        # Default stimulation parameters
        self.stim_params = {
            'interval': 2.0,
            'duration': 100,
            'power': 2.0
        }

        # Default target
        self.target_pos = (512.0, 512.0)

    def run(self):
        """Run the application."""
        # Create and show startup window
        self.startup_window = StartupWindow()
        self.startup_window.start_detection.connect(self._on_start_detection)
        self.startup_window.show()

        # Run event loop
        return self.app.exec()

    def _on_start_detection(self, config):
        """Handle start detection signal from startup window."""
        print("="*70)
        print("Starting AutoTACSI Detection System")
        print("="*70)
        print(f"\nConfiguration:")
        print(f"  Watch folder: {config['watch_folder']}")
        print(f"  Output folder: {config['output_folder']}")
        print(f"  Calibration: {config['calibration_file']}")
        print(f"  Hardware: {'Real' if config['hardware_detected'] else 'Simulated'}")
        if config['hardware_detected']:
            print(f"  Device: {config['hardware_device']}")
        print("")

        try:
            # 1. Load calibration
            print("1. Loading calibration...")
            calibration = GalvoTransform.load(config['calibration_file'])
            print("✓ Calibration loaded")

            # 2. Create detector
            print(f"\n2. Creating detector (method={self.detection_params['method']})...")
            detector = MicrobotDetector(
                method=self.detection_params['method'],
                min_radius=self.detection_params['min_radius'],
                max_radius=self.detection_params['max_radius'],
                threshold_value=self.detection_params['threshold'],
                circularity_threshold=self.detection_params['circularity']
            )
            print("✓ Detector created")

            # 3. Create controller
            print("\n3. Creating stimulation controller...")
            controller = StimulationController()
            print("✓ Controller created")

            # 4. Create galvo controller
            print(f"\n4. Creating galvo controller...")
            if config['use_simulated']:
                self.galvo = GalvoControllerSimulated()
                print("✓ Simulated galvo created (no real hardware)")
            else:
                self.galvo = GalvoController(device=config['hardware_device'])
                print(f"✓ Real galvo created (device={config['hardware_device']})")

            # 5. Create target
            target = Position(self.target_pos[0], self.target_pos[1])
            print(f"\n5. Target set to ({target.x}, {target.y})")

            # 6. Create viewer
            print(f"\n6. Creating viewer...")
            self.viewer = LiveImageViewer(
                show_threshold=False,
                show_parameters=True,  # Start with parameters visible
                show_stimulation=True,  # Start with stimulation controls visible
                window_title="autoTACSI Live Detection",
                initial_method=self.detection_params['method'],
                initial_min_radius=self.detection_params['min_radius'],
                initial_max_radius=self.detection_params['max_radius'],
                initial_threshold=self.detection_params['threshold'],
                initial_circularity=self.detection_params['circularity'],
                initial_stim_duration=self.stim_params['duration'],
                initial_stim_interval=self.stim_params['interval'],
                initial_stim_power=self.stim_params['power'],
                initial_target=self.target_pos
            )
            print("✓ Viewer created")

            # 7. Wire detection parameter signals
            print("\n7. Wiring detection parameter signals...")
            self.viewer.method_changed.connect(detector.set_method)
            self.viewer.min_radius_changed.connect(detector.set_min_radius)
            self.viewer.max_radius_changed.connect(detector.set_max_radius)
            self.viewer.threshold_changed.connect(detector.set_threshold)
            self.viewer.circularity_changed.connect(detector.set_circularity_threshold)
            print("✓ Detection parameter signals wired")

            # 8. Create master coordinator
            print("\n8. Creating master coordinator...")
            self.coordinator = MasterCoordinator(
                detector=detector,
                controller=controller,
                galvo=self.galvo,
                calibration=calibration,
                target=target,
                viewer=self.viewer,
                dual_channel=True,
                provide_threshold=False,  # Can be toggled in UI
                log_folder=None,  # TODO: Add to startup window
                enable_logging=True,
                delete_images_after_use=True,  # TODO: Add to startup window
                stim_interval=self.stim_params['interval'],
                stim_duration=self.stim_params['duration'],
                stim_power_percent=self.stim_params['power'],
                stim_mode='single'
            )
            print("✓ Master coordinator created")

            # 9. Wire stimulation signals
            print("\n9. Wiring stimulation control signals...")
            self.viewer.start_stim_clicked.connect(self.coordinator.start_stimulation)
            self.viewer.stop_stim_clicked.connect(self.coordinator.stop_stimulation)
            self.viewer.stim_duration_changed.connect(self.coordinator.set_stim_duration)
            self.viewer.stim_interval_changed.connect(self.coordinator.set_stim_interval)
            self.viewer.stim_power_changed.connect(self.coordinator.set_stim_power)
            self.viewer.target_selected.connect(lambda x, y: self.coordinator.set_target(Position(x, y)))
            print("✓ Stimulation control signals wired")

            # 10. Setup signal handlers for clean shutdown
            self._setup_signal_handlers()

            # 11. Start detection
            print(f"\n10. Starting detection on folder: {config['watch_folder']}")
            self.coordinator.start_detection(str(config['watch_folder']), pattern="*.tif")
            print("✓ Detection started")

            # 12. Show viewer
            print("\n" + "="*70)
            print("System running! Viewer window will appear shortly.")
            print("")
            print("Viewer Controls:")
            print("  - Use checkboxes to toggle panels")
            print("  - Detection panel: Adjust method, radius, threshold, circularity")
            print("  - Stimulation panel: Start/stop, adjust duration/interval/power")
            print("  - Target selection: Click 'Select Target', then click on image")
            print("")
            print("Close the viewer window to return to startup menu.")
            print("="*70 + "\n")

            self.viewer.show()

            # Connect viewer close event to return to startup
            self.viewer.destroyed.connect(self._on_viewer_closed)

        except Exception as e:
            print(f"\n✗ Error starting detection: {e}")
            import traceback
            traceback.print_exc()

            # Show startup window again
            if self.startup_window:
                self.startup_window.show()

    def _on_viewer_closed(self):
        """Handle viewer window close."""
        print("\nViewer closed. Shutting down detection...")

        # Shutdown coordinator
        if self.coordinator:
            self.coordinator.shutdown()
            # Clear coordinator's reference to galvo to prevent singleton issues
            if hasattr(self.coordinator, 'galvo'):
                self.coordinator.galvo = None
            self.coordinator = None

        # Close hardware
        if self.galvo:
            try:
                self.galvo.close()
            except:
                pass
            self.galvo = None

        # Show startup window again
        if self.startup_window:
            self.startup_window.show()
            print("Returned to startup window.\n")

    def _setup_signal_handlers(self):
        """Setup signal handlers for clean shutdown."""
        def signal_handler(signum, frame):
            print("\n\nSignal received, shutting down...")
            if self.coordinator:
                self.coordinator.shutdown()
                # Clear coordinator's reference to galvo to prevent singleton issues
                if hasattr(self.coordinator, 'galvo'):
                    self.coordinator.galvo = None
            if self.galvo:
                try:
                    self.galvo.close()
                except:
                    pass
            self.app.quit()
            sys.exit(0)

        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)


def main():
    """Main entry point."""
    print("autoTACSI v0.2")
    print("A platform for automating thermally activated cell-signal imaging microbots")
    print("MicroRobotic Bioengineering Lab, 2025")
    print("")

    app = AutoTACSIApplication()
    sys.exit(app.run())


if __name__ == "__main__":
    main()

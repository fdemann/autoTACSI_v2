#!/usr/bin/env python3
"""
Live Viewer Script - Monitor dual-channel images with parameter tuning.

This script demonstrates the full autoTACSI live system with PySide6 viewer:
- Dual-channel display (fluorescence + brightfield)
- Detection overlay on fluorescence
- Live parameter tuning with sliders (toggle on/off in UI)
- Stimulation controls (toggle on/off in UI)
- Optional threshold view for debugging
- Interactive target selection via mouse click

Usage:
    # Basic viewer
    python scripts/run_live_viewer.py --folder /path/to/watch --calibration calibration.json

    # With simulated hardware (testing)
    python scripts/run_live_viewer.py --folder /path/to/watch --simulated

    # Start with parameter panel visible (can toggle in UI)
    python scripts/run_live_viewer.py --folder /path/to/watch --tune-parameters

    # Start with stimulation controls visible (can toggle in UI)
    python scripts/run_live_viewer.py --folder /path/to/watch --show-stimulation

Features:
- Real-time dual-channel image display
- Live detection parameter tuning (threshold, radius, method)
- Toggle panels on/off during operation (no restart needed)
- Stimulation control with live parameter updates
- Interactive target selection (click on image)
- Automatic image pairing (NIS naming: *_c1.tif, *_c2.tif)
- Safe shutdown with signal handling
"""
import argparse
import sys
import signal
from pathlib import Path

from PySide6.QtWidgets import QApplication

from autoTACSI.core import MicrobotDetector, StimulationController, Position
from autoTACSI.hardware import GalvoController, GalvoControllerSimulated
from autoTACSI.calibration import GalvoTransform
from autoTACSI.live import MasterCoordinator
from autoTACSI.gui import LiveImageViewer


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Live microbot detection with PySide6 viewer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic viewer with dual-channel display
  python scripts/run_live_viewer.py --folder /data/nis --calibration calibration.json

  # With parameter tuning panel (sliders for threshold, radius, method)
  python scripts/run_live_viewer.py --folder /data/nis --tune-parameters

  # With threshold view (for debugging detection)
  python scripts/run_live_viewer.py --folder /data/nis --show-threshold

  # With stimulation controls
  python scripts/run_live_viewer.py --folder /data/nis --show-stimulation

  # Full setup with all features
  python scripts/run_live_viewer.py --folder /data/nis --tune-parameters --show-threshold --show-stimulation

  # Simulated hardware (for testing)
  python scripts/run_live_viewer.py --folder /data/nis --simulated --tune-parameters --show-stimulation

Controls:
  Viewer checkboxes (always available):
  - "Show Overlays" - Toggle detection overlays on/off
  - "Detection Parameters" - Show/hide parameter tuning panel
  - "Stimulation Controls" - Show/hide stimulation control panel

  Detection Parameters panel (toggle to show/hide):
  - Detection method dropdown (blob/contour/hough)
  - Min/Max radius sliders
  - Threshold slider (for contour method)
  - Circularity slider (for contour method)

  Stimulation Controls panel (toggle to show/hide):
  - Start/Stop Stimulation buttons
  - Duration spinbox (ms)
  - Interval spinbox (s)
  - Laser power spinbox (%)
  - Mode dropdown (greyed out - future feature)
  - Target selection: Click "Select Target", then click on fluorescence image

  Note: --tune-parameters and --show-stimulation flags only control initial
        visibility. You can toggle panels on/off anytime during operation.
        """
    )

    # Required
    parser.add_argument(
        "--folder",
        required=True,
        help="Folder to monitor for new images"
    )

    # Calibration
    parser.add_argument(
        "--calibration",
        default="calibration.json",
        help="Path to calibration file (default: calibration.json)"
    )

    # Viewer options
    parser.add_argument(
        "--tune-parameters",
        action="store_true",
        help="Show detection parameter panel initially (can be toggled in UI)"
    )
    parser.add_argument(
        "--show-threshold",
        action="store_true",
        help="Show threshold image panel (for debugging detection)"
    )
    parser.add_argument(
        "--show-stimulation",
        action="store_true",
        help="Show stimulation control panel initially (can be toggled in UI)"
    )

    # Target
    parser.add_argument(
        "--target-x",
        type=float,
        default=512.0,
        help="Target X position in pixels (default: 512)"
    )
    parser.add_argument(
        "--target-y",
        type=float,
        default=512.0,
        help="Target Y position in pixels (default: 512)"
    )

    # Detection parameters
    parser.add_argument(
        "--method",
        choices=['blob', 'contour', 'hough'],
        default='contour',
        help="Initial detection method (default: contour)"
    )
    parser.add_argument(
        "--min-radius",
        type=int,
        default=15,
        help="Initial minimum microbot radius in pixels (default: 15)"
    )
    parser.add_argument(
        "--max-radius",
        type=int,
        default=50,
        help="Initial maximum microbot radius in pixels (default: 50)"
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=127,
        help="Initial threshold value 0-255 (default: 127, contour method only)"
    )
    parser.add_argument(
        "--circularity",
        type=float,
        default=0.5,
        help="Initial circularity threshold 0.0-1.0 (default: 0.5, contour method only)"
    )

    # Stimulation parameters
    parser.add_argument(
        "--stim-interval",
        type=float,
        default=2.0,
        help="Stimulation interval in seconds (default: 2.0)"
    )
    parser.add_argument(
        "--stim-duration",
        type=int,
        default=100,
        help="Laser pulse duration in milliseconds (default: 100)"
    )
    parser.add_argument(
        "--stim-power",
        type=float,
        default=2.0,
        help="Laser power as percentage 0-100 (default: 2.0%%)"
    )
    parser.add_argument(
        "--auto-start-stim",
        action="store_true",
        help="Automatically start stimulation (default: manual start)"
    )

    # Hardware
    parser.add_argument(
        "--simulated",
        action="store_true",
        help="Use simulated hardware (for testing)"
    )
    parser.add_argument(
        "--device",
        default="Dev1",
        help="NI-DAQ device name (default: Dev1)"
    )

    # File handling
    parser.add_argument(
        "--keep-images",
        action="store_true",
        help="Keep images after processing (default: delete)"
    )
    parser.add_argument(
        "--pattern",
        default="*.tif",
        help="File pattern to watch (default: *.tif)"
    )

    # Logging
    parser.add_argument(
        "--log-folder",
        help="Folder to save logs (default: no logging)"
    )

    return parser.parse_args()


def setup_signal_handlers(app, coordinator, galvo):
    """Setup signal handlers for clean shutdown."""
    def signal_handler(signum, frame):
        print("\n\nSignal received, shutting down...")
        coordinator.shutdown()
        # Clear coordinator's reference to galvo to prevent singleton issues
        if hasattr(coordinator, 'galvo'):
            coordinator.galvo = None
        # Close galvo to release singleton
        try:
            galvo.close()
        except:
            pass
        app.quit()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)


def main():
    """Main entry point."""
    args = parse_args()

    print("="*70)
    print("AutoTACSI Live Viewer")
    print("="*70)

    # 1. Create Qt application
    print("\n1. Creating Qt application...")
    app = QApplication(sys.argv)
    print("✓ Qt application created")

    # 2. Load calibration
    print(f"\n2. Loading calibration from {args.calibration}...")
    calibration_path = Path(args.calibration)
    if not calibration_path.exists():
        print(f"ERROR: Calibration file not found: {calibration_path}")
        print("Run calibration first: python scripts/calibrate_galvo.py")
        sys.exit(1)

    calibration = GalvoTransform.load(calibration_path)
    print("✓ Calibration loaded")

    # 3. Create detector
    print(f"\n3. Creating detector (method={args.method})...")
    detector = MicrobotDetector(
        method=args.method,
        min_radius=args.min_radius,
        max_radius=args.max_radius,
        threshold_value=args.threshold,
        circularity_threshold=args.circularity
    )
    print("✓ Detector created")

    # 4. Create controller
    print("\n4. Creating stimulation controller...")
    controller = StimulationController()
    print("✓ Controller created")

    # 5. Create galvo controller
    print(f"\n5. Creating galvo controller (simulated={args.simulated})...")
    if args.simulated:
        galvo = GalvoControllerSimulated()
        print("✓ Simulated galvo created (no real hardware)")
    else:
        galvo = GalvoController(device=args.device)
        print(f"✓ Real galvo created (device={args.device})")

    # 6. Create target
    target = Position(args.target_x, args.target_y)
    print(f"\n6. Target set to ({target.x}, {target.y})")

    # 7. Create viewer
    print(f"\n7. Creating viewer...")
    print(f"   - Detection parameters: {args.tune_parameters}")
    print(f"   - Threshold view: {args.show_threshold}")
    print(f"   - Stimulation controls: {args.show_stimulation}")
    viewer = LiveImageViewer(
        show_threshold=args.show_threshold,
        show_parameters=args.tune_parameters,
        show_stimulation=args.show_stimulation,
        window_title="autoTACSI Live Viewer",
        initial_method=args.method,
        initial_min_radius=args.min_radius,
        initial_max_radius=args.max_radius,
        initial_threshold=args.threshold,
        initial_circularity=args.circularity,
        initial_stim_duration=args.stim_duration,
        initial_stim_interval=args.stim_interval,
        initial_stim_power=args.stim_power,
        initial_target=(args.target_x, args.target_y)
    )
    print("✓ Viewer created")

    # 8. Wire detection parameter signals (always wire, panel visibility can be toggled)
    print("\n8. Wiring detection parameter signals...")
    viewer.method_changed.connect(detector.set_method)
    viewer.min_radius_changed.connect(detector.set_min_radius)
    viewer.max_radius_changed.connect(detector.set_max_radius)
    viewer.threshold_changed.connect(detector.set_threshold)
    viewer.circularity_changed.connect(detector.set_circularity_threshold)
    print("✓ Detection parameter signals wired")
    if args.tune_parameters:
        print("   → Parameter panel initially visible (can be toggled in UI)")
    else:
        print("   → Parameter panel initially hidden (can be toggled in UI)")

    # 9. Create master coordinator
    print("\n9. Creating master coordinator...")
    coordinator = MasterCoordinator(
        detector=detector,
        controller=controller,
        galvo=galvo,
        calibration=calibration,
        target=target,
        viewer=viewer,
        dual_channel=True,  # Always use dual-channel mode for viewer
        provide_threshold=args.show_threshold,  # Provide threshold image if requested
        log_folder=args.log_folder,
        enable_logging=True,
        delete_images_after_use=not args.keep_images,
        stim_interval=args.stim_interval,
        stim_duration=args.stim_duration,
        stim_power_percent=args.stim_power,
        stim_mode='single'
    )
    print("✓ Master coordinator created")

    # 10. Wire stimulation signals (always wire, panel visibility can be toggled)
    print("\n10. Wiring stimulation control signals...")
    viewer.start_stim_clicked.connect(coordinator.start_stimulation)
    viewer.stop_stim_clicked.connect(coordinator.stop_stimulation)
    viewer.stim_duration_changed.connect(coordinator.set_stim_duration)
    viewer.stim_interval_changed.connect(coordinator.set_stim_interval)
    viewer.stim_power_changed.connect(coordinator.set_stim_power)
    viewer.target_selected.connect(lambda x, y: coordinator.set_target(Position(x, y)))
    print("✓ Stimulation control signals wired")
    print("   → Target selection enabled (click on fluorescence image)")
    if args.show_stimulation:
        print("   → Stimulation panel initially visible (can be toggled in UI)")
    else:
        print("   → Stimulation panel initially hidden (can be toggled in UI)")

    # 11. Setup signal handlers
    setup_signal_handlers(app, coordinator, galvo)

    # 12. Start detection
    print(f"\n11. Starting detection on folder: {args.folder}")
    coordinator.start_detection(args.folder, pattern=args.pattern)
    print("✓ Detection started")

    # 13. Optionally auto-start stimulation
    if args.auto_start_stim:
        print("\n12. Auto-starting stimulation...")
        coordinator.start_stimulation()
        print("✓ Stimulation started")

    # 14. Show viewer and start Qt event loop
    print("\n" + "="*70)
    print("System running! Viewer window will appear shortly.")
    print("")
    print("Viewer Controls:")
    print("  - Use checkboxes to toggle panels: 'Detection Parameters', 'Stimulation Controls'")
    print("  - Detection panel: Adjust method, radius, threshold, circularity in real-time")
    print("  - Stimulation panel: Start/stop, adjust duration/interval/power")
    print("  - Target selection: Click 'Select Target', then click on fluorescence image")
    print("")
    print("Close the viewer window to quit.")
    print("="*70 + "\n")

    viewer.show()

    try:
        sys.exit(app.exec())
    finally:
        # Ensure clean shutdown
        coordinator.shutdown()
        # Clear coordinator's reference to galvo to prevent singleton issues
        if hasattr(coordinator, 'galvo'):
            coordinator.galvo = None
        # Close galvo to release singleton
        galvo.close()
        print("\nShutdown complete. Goodbye!")


if __name__ == "__main__":
    main()

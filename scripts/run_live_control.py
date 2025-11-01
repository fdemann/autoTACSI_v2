#!/usr/bin/env python3
"""
Live Control Script - Monitor images, detect microbots, and optionally stimulate.

This script uses the new modular architecture:
- MasterCoordinator: State machine and orchestration
- DetectionCoordinator: Image monitoring and detection
- StimulationCoordinator: Timer-based stimulation

Usage:
    python scripts/run_live_control.py --folder /path/to/watch --calibration calibration.json

    # Start detection, then enable stimulation via keyboard input
    # Press 's' to start/stop stimulation
    # Press 'q' to quit

Features:
- Decoupled detection and stimulation
- Toggle stimulation on/off during experiment
- Configurable stimulation interval
- Safe shutdown with signal handling
"""
import argparse
import sys
import signal
import time
from pathlib import Path

from autoTACSI.core import MicrobotDetector, StimulationController, Position
from autoTACSI.hardware import GalvoController, GalvoControllerSimulated
from autoTACSI.calibration import GalvoTransform
from autoTACSI.live import MasterCoordinator


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Live microbot detection and control",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Real hardware
  python scripts/run_live_control.py --folder /data/nis --calibration calibration.json

  # Simulated hardware (testing)
  python scripts/run_live_control.py --folder /data/nis --simulated

Controls:
  's' - Toggle stimulation on/off
  'i' - Change stimulation interval
  'q' - Quit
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
        help="Detection method (default: contour)"
    )
    parser.add_argument(
        "--min-radius",
        type=int,
        default=15,
        help="Minimum microbot radius in pixels (default: 15)"
    )
    parser.add_argument(
        "--max-radius",
        type=int,
        default=50,
        help="Maximum microbot radius in pixels (default: 50)"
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


def setup_signal_handlers(coordinator):
    """Setup signal handlers for clean shutdown."""
    def signal_handler(signum, frame):
        print("\n\nSignal received, shutting down...")
        coordinator.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)


def print_instructions():
    """Print user instructions."""
    print("\n" + "="*70)
    print("LIVE CONTROL - Interactive Mode")
    print("="*70)
    print("Commands:")
    print("  's' - Toggle stimulation on/off")
    print("  'i' - Change stimulation interval")
    print("  't' - Change target position")
    print("  'q' - Quit")
    print("="*70 + "\n")


def interactive_control_loop(coordinator):
    """Run interactive control loop."""
    print_instructions()

    while True:
        try:
            # Non-blocking input (with timeout)
            # Note: This is a simple implementation. For production, use threading or async
            print("\nEnter command (s/i/t/q): ", end='', flush=True)
            cmd = input().strip().lower()

            if cmd == 'q':
                print("Quitting...")
                coordinator.shutdown()
                break

            elif cmd == 's':
                state = coordinator.get_state()
                if state['stimulation_running']:
                    coordinator.stop_stimulation()
                    print("✓ Stimulation stopped")
                else:
                    try:
                        coordinator.start_stimulation()
                        print("✓ Stimulation started")
                    except ValueError as e:
                        print(f"✗ Cannot start stimulation: {e}")

            elif cmd == 'i':
                print("Enter new interval (seconds): ", end='', flush=True)
                try:
                    interval = float(input().strip())
                    coordinator.set_stim_interval(interval)
                    print(f"✓ Interval changed to {interval}s")
                except ValueError:
                    print("✗ Invalid interval")

            elif cmd == 't':
                print("Enter new target X: ", end='', flush=True)
                try:
                    x = float(input().strip())
                    print("Enter new target Y: ", end='', flush=True)
                    y = float(input().strip())
                    coordinator.set_target(Position(x, y))
                    print(f"✓ Target changed to ({x}, {y})")
                except ValueError:
                    print("✗ Invalid coordinates")

            else:
                print(f"Unknown command: {cmd}")

            # Print current state
            state = coordinator.get_state()
            print(f"\nCurrent state:")
            print(f"  Detection: {'RUNNING' if state['detection_running'] else 'STOPPED'}")
            print(f"  Stimulation: {'RUNNING' if state['stimulation_running'] else 'STOPPED'}")
            print(f"  Tracked bots: {state['num_tracked_bots']}")
            print(f"  Frames processed: {state['detection_stats']['frame_count']}")
            if state['stimulation_running']:
                print(f"  Stimulations delivered: {state['stim_stats']['stim_count']}")

        except KeyboardInterrupt:
            print("\n\nQuitting...")
            coordinator.shutdown()
            break
        except Exception as e:
            print(f"Error: {e}")


def main():
    """Main entry point."""
    args = parse_args()

    print("="*70)
    print("AutoTACSI Live Control")
    print("="*70)

    # 1. Load calibration
    print(f"\n1. Loading calibration from {args.calibration}...")
    calibration_path = Path(args.calibration)
    if not calibration_path.exists():
        print(f"ERROR: Calibration file not found: {calibration_path}")
        print("Run calibration first: python scripts/calibrate_galvo.py")
        sys.exit(1)

    calibration = GalvoTransform.load(calibration_path)
    print("✓ Calibration loaded")

    # 2. Create detector
    print(f"\n2. Creating detector (method={args.method})...")
    detector = MicrobotDetector(
        method=args.method,
        min_radius=args.min_radius,
        max_radius=args.max_radius
    )
    print("✓ Detector created")

    # 3. Create controller
    print("\n3. Creating stimulation controller...")
    controller = StimulationController()
    print("✓ Controller created")

    # 4. Create galvo controller
    print(f"\n4. Creating galvo controller (simulated={args.simulated})...")
    if args.simulated:
        galvo = GalvoControllerSimulated()
        print("✓ Simulated galvo created (no real hardware)")
    else:
        galvo = GalvoController(device=args.device)
        print(f"✓ Real galvo created (device={args.device})")

    # 5. Create target
    target = Position(args.target_x, args.target_y)
    print(f"\n5. Target set to ({target.x}, {target.y})")

    # 6. Create master coordinator
    print("\n6. Creating master coordinator...")
    coordinator = MasterCoordinator(
        detector=detector,
        controller=controller,
        galvo=galvo,
        calibration=calibration,
        target=target,
        log_folder=args.log_folder,
        enable_logging=True,
        delete_images_after_use=not args.keep_images,
        stim_interval=args.stim_interval,
        stim_duration=args.stim_duration,
        stim_mode='single'
    )
    print("✓ Master coordinator created")

    # 7. Setup signal handlers
    setup_signal_handlers(coordinator)

    # 8. Start detection
    print(f"\n7. Starting detection on folder: {args.folder}")
    coordinator.start_detection(args.folder, pattern=args.pattern)
    print("✓ Detection started")

    # 9. Optionally auto-start stimulation
    if args.auto_start_stim:
        print("\n8. Auto-starting stimulation...")
        coordinator.start_stimulation()
        print("✓ Stimulation started")

    # 10. Enter interactive control loop
    print("\n" + "="*70)
    print("System running! Use commands to control stimulation.")
    print("="*70)

    try:
        interactive_control_loop(coordinator)
    finally:
        # Ensure clean shutdown
        coordinator.shutdown()
        print("\nShutdown complete. Goodbye!")


if __name__ == "__main__":
    main()

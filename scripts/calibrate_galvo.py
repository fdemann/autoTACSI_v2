#!/usr/bin/env python3
"""
Galvo Calibration Script

Run this to calibrate the galvo-to-pixel transformation.

Usage:
    python scripts/calibrate_galvo.py --folder C:\Data\nis_output
"""
import argparse
import signal
import sys
from pathlib import Path
from autoTACSI.hardware.galvo_controller import GalvoController
from autoTACSI.calibration import CalibrationCoordinator

# Global reference to galvo controller for signal handlers
_galvo_controller = None


def signal_handler(signum, frame):
    """
    Handle termination signals to ensure safe hardware shutdown.

    This is CRITICAL for safety: if the terminal is closed or the process
    is killed while the laser is on, we MUST turn it off and center the galvos.
    """
    signal_name = signal.Signals(signum).name
    print(f"\n\n{'!'*60}")
    print(f"!!! SIGNAL RECEIVED: {signal_name} !!!")
    print(f"!!! Performing emergency shutdown of laser and galvo !!!")
    print(f"{'!'*60}\n")

    global _galvo_controller
    if _galvo_controller is not None:
        try:
            _galvo_controller.close()
            print("✓ Hardware safely shut down")
        except Exception as e:
            print(f"✗ Error during emergency shutdown: {e}")
            # Try a more forceful approach
            try:
                if hasattr(_galvo_controller, '_laser_task') and _galvo_controller._laser_task:
                    _galvo_controller._laser_task.write(0.0)
                if hasattr(_galvo_controller, '_galvo_task') and _galvo_controller._galvo_task:
                    _galvo_controller._galvo_task.write([0.0, 0.0])
                print("✓ Emergency hardware reset completed")
            except Exception as e2:
                print(f"✗ Critical failure in emergency shutdown: {e2}")
    else:
        print("⚠ No hardware controller to shut down")

    print("\nExiting...")
    sys.exit(0)


def main():
    parser = argparse.ArgumentParser(description='Calibrate galvo system')
    parser.add_argument('--folder', required=True,
                       help='Folder where NIS saves images')
    parser.add_argument('--laser-power', type=float, default=0.02,
                       help='Laser power for calibration (default: 0.02 = 2%%)')
    parser.add_argument('--device', default='Dev1',
                       help='NI-DAQ device name (default: Dev1)')
    parser.add_argument('--delete-images', action='store_true',
                       help='Delete calibration images after use (default: keep for review)')

    args = parser.parse_args()

    # Register signal handlers BEFORE initializing hardware
    # This ensures cleanup happens even if terminal is closed
    print("\nRegistering safety signal handlers...")
    signal.signal(signal.SIGINT, signal_handler)   # Ctrl+C
    signal.signal(signal.SIGTERM, signal_handler)  # kill command
    signal.signal(signal.SIGHUP, signal_handler)   # Terminal closed
    print("✓ Signal handlers registered for SIGINT, SIGTERM, SIGHUP")

    print("\nInitializing hardware...")

    # Create galvo controller and register globally for signal handlers
    global _galvo_controller
    galvo = GalvoController(
        device=args.device,
        x_channel=24,
        y_channel=25,
        laser_channel=8,
        galvo_range=0.8,
        laser_max=5.0
    )
    _galvo_controller = galvo  # Register for signal handlers
    
    # Create calibration coordinator
    coordinator = CalibrationCoordinator(
        galvo=galvo,
        watch_folder=args.folder,
        laser_power=args.laser_power,
        delete_images_after_use=args.delete_images
    )
    
    # Run calibration
    try:
        transform = coordinator.run_calibration()
        if transform:
            print("\n✓ Calibration complete!")
            print("You can now use this calibration in your control scripts.")
        else:
            print("\n✗ Calibration cancelled or failed")
    except KeyboardInterrupt:
        print("\n\nCalibration interrupted by user")
    finally:
        # Clear coordinator's reference to prevent singleton issues
        coordinator.galvo = None
        galvo.close()
        _galvo_controller = None  # Clear global reference after cleanup


if __name__ == '__main__':
    main()
#!/usr/bin/env python3
"""
Test script to verify signal handling in calibrate_galvo.py

This demonstrates that signal handlers properly shut down the hardware
when the terminal is closed or the process is killed.
"""
import signal
import sys
import time
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from autoTACSI.hardware.galvo_controller import GalvoControllerSimulated

# Global reference to galvo controller for signal handlers
_galvo_controller = None


def signal_handler(signum, frame):
    """Handle termination signals to ensure safe hardware shutdown."""
    signal_name = signal.Signals(signum).name
    print(f"\n\n{'!'*60}")
    print(f"!!! SIGNAL RECEIVED: {signal_name} !!!")
    print(f"!!! Performing emergency shutdown of laser and galvo !!!")
    print(f"{'!'*60}\n")

    global _galvo_controller
    if _galvo_controller is not None:
        try:
            print(f"Before close: laser_on={_galvo_controller.is_laser_on()}, "
                  f"position={_galvo_controller.get_position()}")
            _galvo_controller.close()
            print("✓ Hardware safely shut down")
        except Exception as e:
            print(f"✗ Error during emergency shutdown: {e}")
    else:
        print("⚠ No hardware controller to shut down")

    print("\nExiting...")
    sys.exit(0)


def main():
    global _galvo_controller

    # Register signal handlers
    print("Registering safety signal handlers...")
    signal.signal(signal.SIGINT, signal_handler)   # Ctrl+C
    signal.signal(signal.SIGTERM, signal_handler)  # kill command
    signal.signal(signal.SIGHUP, signal_handler)   # Terminal closed
    print("✓ Signal handlers registered for SIGINT, SIGTERM, SIGHUP\n")

    # Create simulated galvo controller
    print("Creating simulated galvo controller...")
    galvo = GalvoControllerSimulated(
        device="Dev1",
        x_channel=24,
        y_channel=25,
        laser_channel=8,
        galvo_range=0.8,
        laser_max=5.0
    )
    _galvo_controller = galvo
    print("✓ Controller created and registered globally\n")

    # Simulate continuous stimulation (like during calibration)
    print("Starting continuous stimulation (simulating calibration)...")
    galvo.start_continuous(0.4, 0.4, 0.02)  # Top-right quadrant at 2%
    print(f"Laser is ON: {galvo.is_laser_on()}")
    print(f"Position: {galvo.get_position()}\n")

    # Wait for signal
    print("=" * 60)
    print("TEST: Press Ctrl+C to test signal handling")
    print("      Or send SIGTERM/SIGHUP from another terminal:")
    print(f"      kill -TERM {sys.argv[0] if len(sys.argv) > 1 else '<PID>'}")
    print(f"      kill -HUP {sys.argv[0] if len(sys.argv) > 1 else '<PID>'}")
    print("=" * 60)
    print("\nWaiting for signal... (laser is ON in simulation)")

    try:
        # Keep running until signal received
        while True:
            time.sleep(1)
    finally:
        # This should be caught by signal handler, but just in case
        print("\nFinal cleanup in finally block...")
        if _galvo_controller:
            _galvo_controller.close()
            _galvo_controller = None


if __name__ == '__main__':
    print(f"Process PID: {signal.os.getpid()}\n")
    main()

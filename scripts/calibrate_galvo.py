#!/usr/bin/env python3
"""
Galvo Calibration Script

Run this to calibrate the galvo-to-pixel transformation.

Usage:
    python scripts/calibrate_galvo.py --folder C:\Data\nis_output
"""
import argparse
from pathlib import Path
from autoTACSI.hardware.galvo_controller import GalvoController
from autoTACSI.calibration import CalibrationCoordinator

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

    print("\nInitializing hardware...")

    # GalvoController installs its own emergency shutdown handlers
    galvo = GalvoController(
        device=args.device,
        x_channel=24,
        y_channel=25,
        laser_channel=8,
        galvo_range=0.8,
        laser_max=5.0
    )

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


if __name__ == '__main__':
    main()
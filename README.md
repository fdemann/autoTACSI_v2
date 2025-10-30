# autoTACSI v2 - Live Microscopy Control System

Clean, modular implementation for real-time microbot navigation with closed-loop laser control.

## Features

- **Real-time detection** with 3 detection methods (blob, contour, Hough circle)
- **File-based workflow** - NIS saves images → Python monitors folder → detects microbots → galvo control
- **Calibration system** - Interactive galvo-to-pixel transformation with 4-point calibration
- **Safety-enforced galvo control** with strict voltage violation checking
- **Continuous laser control** - Start/stop methods for sustained laser output (calibration, manual control)
- **Live visualization** with real-time matplotlib overlay
- **CSV logging** of detections, voltages, and timestamps
- **Modular architecture** for easy testing and development
- **Hardware simulation mode** for testing without physical galvo/laser

## Quick Setup

### Option 1: Conda Environment (Recommended)

Create a conda environment with all dependencies:

```bash
cd autoTACSI_v2
conda env create --prefix ./env -f environment.yml
conda activate ./env
```

This creates a local environment in `./env/` with Python 3.10, OpenCV, numpy, scikit-image, watchdog, nidaqmx, and autoTACSI installed in editable mode.

### Option 2: Pip Install

If you prefer pip:

```bash
cd autoTACSI_v2
pip install -e .  # Basic install
pip install -e ".[hardware]"  # With hardware support (nidaqmx)
```

### Verify Installation

```bash
python -c "import autoTACSI; print('autoTACSI loaded successfully')"
```

## Project Structure

```
autoTACSI_v2/
├── setup.py                           # Package installation
├── environment.yml                    # Conda environment definition
├── README.md                          # This file
│
├── autoTACSI/                         # Main package
│   ├── core/                          # Detection & control logic
│   │   ├── types.py                   # Data structures (Position, Microbot)
│   │   ├── detector.py                # MicrobotDetector (3 detection methods)
│   │   └── controller.py              # StimulationController
│   │
│   ├── hardware/                      # Hardware interfaces
│   │   └── galvo_controller.py        # GalvoController with safety enforcement
│   │
│   ├── calibration/                   # Calibration system
│   │   ├── calibration_coordinator.py # CalibrationCoordinator workflow
│   │   ├── click_selector.py          # Interactive laser spot selection
│   │   └── transform.py               # GalvoTransform (voltage↔pixel mapping)
│   │
│   ├── live/                          # Real-time control
│   │   ├── file_watcher.py            # FileWatcher for monitoring NIS folder
│   │   ├── master_coordinator.py      # MasterCoordinator (detection→control loop)
│   │   └── live_debug_viewer.py       # LiveDebugViewer (real-time visualization)
│   │
│   ├── visualization/                 # Visualization tools
│   │   └── overlay.py                 # Visualizer for drawing detections/targets
│   │
│   └── utils/                         # Utilities
│       └── image_io.py                # Image loading/saving (TIFF, PNG, JPG)
│
└── scripts/                           # Executable test/demo scripts
    ├── callibrate_galvo.py            # Galvo calibration routine
    ├── test_detection.py              # Static image detection with interactive viz
    ├── test_live_detection.py         # Live folder monitoring + detection
    ├── test_live_detection_save.py    # Live detection with CSV logging
    ├── test_live_detection_tune.py    # Interactive parameter tuning
    └── run_live_control.py            # Full live control system
```

## Usage

### 0. Calibrate Galvo System (First Time Setup)

**Important**: Run calibration before using the closed-loop control system to establish accurate voltage-to-pixel mapping.

```bash
python scripts/callibrate_galvo.py --folder /path/to/nis/output
```

This interactive script will:
1. Move the laser to 4 calibration points (one in each quadrant)
2. Wait for you to capture images with NIS
3. Let you click on the laser spot in each image
4. Compute and save the transformation to `calibration.json`

**Calibration workflow:**
- Remove filters so the laser is visible on camera
- Set laser power low (default 2%) for safety
- The script fires the laser continuously at each point
- Capture image in NIS when laser is on
- Click the center of the laser spot when prompted
- Calibration file is saved and can be loaded in control scripts

### 1. Test Detection on Static Images (No Hardware)

Test detection parameters on a single image with interactive visualization:

```bash
python scripts/test_detection.py path/to/image.tif
```

### 2. Tune Detection Parameters Interactively

Test detection on the first image in a folder, tune parameters, then process the rest:

```bash
python scripts/test_live_detection_tune.py /path/to/image/folder
```

This script:
- Shows first image with detected microbots
- Lets you adjust parameters interactively
- Processes remaining images with tuned parameters

### 3. Live Detection (Monitor Folder, No Galvo Control)

Monitor a folder for new images and detect microbots in real-time:

```bash
python scripts/test_live_detection.py /path/to/watch/folder
```

### 4. Live Detection with CSV Logging

Monitor folder, detect microbots, and save annotated images with CSV log:

```bash
python scripts/test_live_detection_save.py /path/to/watch/folder /path/to/output/folder
```

Creates:
- Annotated images with detected microbots highlighted
- CSV file with timestamps, frame numbers, and detection coordinates

### 5. Full Live Control (With Galvo/Laser Hardware)

Run complete closed-loop control with detection → galvo stimulation:

```bash
python scripts/run_live_control.py
```

**Note**: Requires NI-DAQ hardware and proper galvo/laser setup. Uses hardware simulation mode if NI-DAQ not detected.

## Development Workflow

The recommended workflow for developing with autoTACSI:

1. **Test detection on static images** - Use `test_detection.py` to verify detection works
2. **Tune parameters** - Use `test_live_detection_tune.py` for interactive parameter adjustment
3. **Test live detection** - Use `test_live_detection.py` to verify folder monitoring works
4. **Calibrate the galvo system** - Run `callibrate_galvo.py` to establish voltage-to-pixel mapping
5. **Add galvo control** - Integrate hardware once detection is reliable and system is calibrated
6. **Test & iterate** - Start with simulated hardware, then move to real galvo/laser

## Detection Methods

The `MicrobotDetector` class supports 3 detection methods:

### 1. Blob Detection
```python
from autoTACSI.core.detector import MicrobotDetector

detector = MicrobotDetector(
    method='blob',
    min_radius=15,
    max_radius=50
)
```

Uses OpenCV's `SimpleBlobDetector` to find circular features.

### 2. Contour Detection
```python
detector = MicrobotDetector(
    method='contour',
    min_radius=15,
    max_radius=50,
    threshold=127  # Or 'auto' for Otsu thresholding
)
```

Thresholds image, finds contours, filters by circularity and size.

### 3. Hough Circle Detection
```python
detector = MicrobotDetector(
    method='hough',
    min_radius=15,
    max_radius=50
)
```

Uses Hough Circle Transform to detect circular objects.

## Configuration

Detection parameters are currently configured directly in scripts. Common parameters:

```python
# In your script
detector = MicrobotDetector(
    method='contour',      # 'blob', 'contour', or 'hough'
    min_radius=15,         # Minimum microbot radius (pixels)
    max_radius=50,         # Maximum microbot radius (pixels)
    threshold='auto'       # Threshold value or 'auto' for Otsu
)
```

Hardware parameters are set in the `GalvoController`:

```python
from autoTACSI.hardware.galvo_controller import GalvoController

galvo = GalvoController(
    device_name="Dev1",
    x_channel="ao0",
    y_channel="ao1",
    laser_channel="ao2",
    simulate=False  # Set True for testing without hardware
)

# For continuous laser control (e.g., during calibration)
galvo.start_continuous(voltage_x=0.4, voltage_y=0.4, laser_power=0.02)
# ... take image, process ...
galvo.stop_continuous()
```

Calibration can be loaded from file:

```python
from autoTACSI.calibration import GalvoTransform

transform = GalvoTransform.load('calibration.json')
pixel_coords = transform.voltage_to_pixel((0.4, 0.4))
voltage_coords = transform.pixel_to_voltage((512, 512))
```

## Safety Features

The `GalvoController` implements strict safety enforcement:

### Voltage Violation Detection
- **Galvo absolute max**: ±0.8V (raises `VoltageViolationError` if exceeded)
- **Laser absolute max**: 5.0V (raises `VoltageViolationError` if exceeded)
- All movements are checked before execution
- Emergency stop triggered automatically on violations

### Safety Mechanisms
- Voltage history tracking for debugging
- Simulated mode for testing without hardware
- Exception-based error handling (operations fail loudly rather than silently)
- Input validation on all control commands

Example safety-enforced usage:

```python
galvo = GalvoController(device_name="Dev1", simulate=False)

try:
    galvo.move_to(x=0.5, y=0.5)  # Safe - within bounds
    galvo.laser_on(power=4.0)     # Safe - below 5.0V max
    galvo.move_to(x=1.0, y=1.0)  # Raises VoltageViolationError!
except VoltageViolationError as e:
    print(f"Safety violation: {e}")
    galvo.emergency_stop()
```

## Architecture

The system follows a modular pipeline:

```
Image Acquisition → Detection → Control Calculation → Galvo Execution
       ↓                ↓              ↓                    ↓
   FileWatcher    MicrobotDetector  Controller      GalvoController
                                                           ↓
                                                    Safety Checks
```

The `MasterCoordinator` orchestrates this pipeline for live control.

## Image Format Support

The system handles multiple image formats automatically:

- **TIFF** (8-bit and 16-bit) - Primary format from Nikon NIS
- **PNG** (8-bit)
- **JPG** (8-bit)

16-bit images are automatically converted to 8-bit for processing.

## Known Limitations

- **Single microbot tracking** - Currently targets only the first detected microbot
- **No trajectory prediction** - Stimulation is reactive, not predictive
- **Config files not yet created** - Configuration is done in code (except calibration which uses JSON)

## Future Enhancements

- Multi-microbot tracking and selection
- Trajectory prediction and path planning
- YAML-based configuration files for detection and control parameters
- Real-time performance metrics and logging improvements
- Automated testing suite
- Advanced calibration validation and refinement tools

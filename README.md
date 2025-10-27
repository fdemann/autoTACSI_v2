# autoTACSI v2 - Live Microscopy Control System

Clean, modular implementation for real-time microbot navigation with closed-loop laser control.

## Features

- **Real-time detection** from microscope images
- **File-based workflow** (NIS saves → Python processes → Galvo controls)
- **Calibration system** for pixel ↔ galvo voltage mapping
- **Safety systems** for laser control
- **Modular architecture** for easy testing and development

## Quick Setup

### 1. Install the package

```bash
cd autoTACSI_v2
pip install -e .
```

This installs autoTACSI in "editable" mode - changes you make take effect immediately.

### 2. For hardware integration (optional):

```bash
pip install -e ".[hardware]"
```

### 3. Verify installation

```bash
python -c "import autoTACSI; print(autoTACSI.__version__)"
```

## Project Structure

```
autoTACSI_v2/
├── setup.py                    # Package installation
├── README.md                   # This file
│
├── autoTACSI/                  # Main package
│   ├── core/                   # Detection & control logic
│   │   ├── types.py           # Data structures
│   │   ├── detector.py        # Microbot detection
│   │   └── controller.py      # Stimulation calculations
│   │
│   ├── hardware/               # Hardware interfaces
│   │   ├── galvo_controller.py   # Galvo/laser control
│   │   ├── calibration.py        # Pixel ↔ voltage mapping
│   │   └── safety.py             # Safety checks
│   │
│   ├── live/                   # Real-time control
│   │   ├── file_watcher.py    # Monitor NIS output folder
│   │   └── control_loop.py    # Main control coordinator
│   │
│   ├── visualization/          # Visualization tools
│   │   └── overlay.py         # Draw detections
│   │
│   └── utils/                  # Utilities
│       ├── image_io.py        # Image loading/saving
│       └── config.py          # Configuration management
│
├── scripts/                    # Executable scripts
│   ├── test_detection.py      # Test detection on images
│   ├── calibrate_galvo.py     # Run calibration routine
│   └── run_live_control.py    # Main entry point
│
└── configs/                    # Configuration files
    ├── detection_params.yaml  # Detection settings
    └── hardware_config.yaml   # Hardware settings
```

## Usage

### Test Detection (No Hardware Required)

```bash
python scripts/test_detection.py path/to/image.tif --interactive
```

### Calibrate Galvo

```bash
python scripts/calibrate_galvo.py
```

### Run Live Control

```bash
python scripts/run_live_control.py --config configs/hardware_config.yaml
```

## Development Workflow

1. **Test detection first** - Get detection working on static images
2. **Implement galvo control** - Test galvo independently
3. **Calibrate** - Map pixels to galvo voltages
4. **Integrate** - Bring everything together in control loop
5. **Test & iterate** - Start simple, add features gradually

## Configuration

Edit `configs/detection_params.yaml` to tune detection:

```yaml
detection:
  method: contour  # blob, contour, or hough
  min_radius: 15
  max_radius: 50
  threshold: auto
```

Edit `configs/hardware_config.yaml` for hardware settings:

```yaml
galvo:
  device: "Dev1"
  x_channel: "ao0"
  y_channel: "ao1"
  voltage_range: [-10, 10]
  
calibration:
  matrix: [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
```

## Safety Features

- Galvo position bounds checking
- Maximum stimulation time limits
- Emergency stop capability
- Watchdog timers

## Next Steps

See `docs/DEVELOPMENT_PLAN.md` for detailed implementation roadmap.

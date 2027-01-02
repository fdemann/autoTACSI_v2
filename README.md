# autoTACSI v0.2

**A platform for automating thermally activated cell-signal imaging microbots**

*MicroRobotic Bioengineering Lab, 2025*

---

Clean, modular implementation for real-time microbot navigation with closed-loop laser control.

## Features

- **Real-time detection** with 3 detection methods (blob, contour, Hough circle)
- **File-based workflow** - NIS saves images → Python monitors folder → detects microbots → galvo control
- **Decoupled detection and stimulation** - Run detection independently, toggle stimulation on/off during experiments
- **Timer-based stimulation** - Stimulation rate independent of image acquisition rate
- **PySide6 GUI** - Modern Qt-based interface with startup menu, live dual-channel viewer, and interactive controls
- **Calibration system** - Interactive galvo-to-pixel transformation with 4-point calibration (PySide6-based)
- **Safety-enforced galvo control** with strict voltage violation checking
- **Continuous laser control** - Start/stop methods for sustained laser output (calibration, manual control)
- **Interactive control** - Toggle stimulation, change parameters, adjust targets during runtime
- **Multi-bot ready architecture** - Infrastructure for tracking multiple microbots (Phase 2)
- **Thread-safe state management** - Safe concurrent detection and stimulation
- **Live visualization** - Dual-channel display with real-time overlays and parameter tuning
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
│   │   ├── types.py                   # Data structures (Position, Microbot, TrackedMicrobot)
│   │   ├── detector.py                # MicrobotDetector (3 detection methods)
│   │   └── controller.py              # StimulationController
│   │
│   ├── hardware/                      # Hardware interfaces
│   │   └── galvo_controller.py        # GalvoController with safety enforcement
│   │
│   ├── calibration/                   # Calibration system
│   │   ├── calibration_coordinator.py # CalibrationCoordinator workflow
│   │   ├── click_selector.py          # PySide6-based laser spot selection
│   │   └── transform.py               # GalvoTransform (voltage↔pixel mapping)
│   │
│   ├── live/                          # Real-time control (MODULAR ARCHITECTURE)
│   │   ├── file_watcher.py            # FileWatcher for monitoring NIS folder
│   │   ├── detection_coordinator.py   # DetectionCoordinator (image-driven detection)
│   │   ├── stimulation_coordinator.py # StimulationCoordinator (timer-based stimulation)
│   │   ├── master_coordinator.py      # MasterCoordinator (state machine + orchestration)
│   │   ├── tracker.py                 # MicrobotTracker (multi-bot tracking - Phase 2)
│   │   ├── image_pair_buffer.py       # ImagePairBuffer (dual-channel pairing)
│   │   └── live_debug_viewer.py       # LiveDebugViewer (matplotlib-based, legacy)
│   │
│   ├── gui/                           # PySide6 GUI components
│   │   ├── startup_window.py          # StartupWindow (configuration/launcher menu)
│   │   └── live_viewer.py             # LiveImageViewer (dual-channel viewer with controls)
│   │
│   ├── visualization/                 # Visualization tools
│   │   └── overlay.py                 # Visualizer for drawing detections/targets
│   │
│   └── utils/                         # Utilities
│       └── image_io.py                # Image loading/saving (TIFF, PNG, JPG)
│
└── scripts/                           # Executable scripts
    ├── run_autotacsi.py               # Main GUI application (recommended for most users)
    ├── run_live_viewer.py             # GUI viewer with CLI args (power users/automation)
    ├── calibrate_galvo.py             # Galvo calibration routine
    └── test_live_detection_tune.py    # Interactive parameter tuning
```

## Usage

### Choosing the Right Entry Point

AutoTACSI provides **two main entry points** for different use cases:

#### 1. `run_autotacsi.py` - GUI Application (Recommended for Most Users)

**Best for:** Interactive use, first-time setup, calibration workflow

```bash
python scripts/run_autotacsi.py
```

**Features:**
- **Startup menu** with visual configuration
- Folder selection (watch folder, output folder)
- Hardware detection and status
- Integrated calibration workflow (create or load calibration)
- "Start Detection" button (enabled when calibration loaded)
- Returns to menu when viewer closes

**Workflow:**
1. Launch → Startup window appears
2. Select folders via Browse buttons
3. Hardware auto-detected (or use simulated)
4. Calibrate laser OR load existing calibration
5. Click "Start Detection" → Live viewer opens
6. Close viewer → Return to startup menu

**Use this when:**
- Setting up for the first time
- Need to calibrate before running
- Want visual feedback and easy configuration
- Running experiments interactively

---

#### 2. `run_live_viewer.py` - GUI Viewer with CLI Arguments (Power Users)

**Best for:** Automation, scripting, known configurations

```bash
# With real hardware
python scripts/run_live_viewer.py \
    --folder /path/to/nis \
    --calibration calibration.json

# With simulated hardware
python scripts/run_live_viewer.py \
    --folder /path/to/test \
    --simulated \
    --tune-parameters
```

**Features:**
- Same GUI viewer as `run_autotacsi.py`
- Configured via command-line arguments
- No startup menu
- Direct launch to detection

**Use this when:**
- You already have a calibration file
- Automating experiments with scripts
- Known folder paths and settings
- Want to skip the startup menu

---

**Summary:**

| Entry Point | Interface | Configuration | Best For |
|------------|-----------|---------------|----------|
| `run_autotacsi.py` | GUI Menu + Viewer | Interactive (GUI) | First-time users, calibration workflow |
| `run_live_viewer.py` | Viewer Only | CLI Arguments | Power users, automation, known configs |

**Note:** Both entry points create the same underlying component architecture (MasterCoordinator → DetectionCoordinator + StimulationCoordinator). They differ only in how you configure and interact with the system.

---

### 0. Calibrate Galvo System (First Time Setup)

**Important**: Run calibration before using the closed-loop control system to establish accurate voltage-to-pixel mapping.

#### Option A: GUI-Based Calibration (Recommended)

Use the startup menu in `run_autotacsi.py`:

```bash
python scripts/run_autotacsi.py
```

1. Select watch folder
2. Verify hardware detected
3. Click "Calibrate Laser" button
4. Follow on-screen instructions
5. Calibration saved to `calibration.json`

#### Option B: Standalone Calibration Script

```bash
python scripts/calibrate_galvo.py --folder /path/to/nis/output
```

**Calibration workflow (both methods):**
- Remove filters so the laser is visible on camera
- Set laser power low (default 2%) for safety
- The system fires the laser continuously at 4 points (one per quadrant)
- Capture image in NIS when laser is on at each point
- Click the center of the laser spot in the PySide6 dialog
- Transformation computed and saved to `calibration.json`

**Note:** Calibration now uses PySide6 dialogs instead of matplotlib for consistency with the main GUI.

### 1. Tune Detection Parameters Interactively

Test detection on the first image in a folder, tune parameters, then process the rest:

```bash
python scripts/test_live_detection_tune.py /path/to/image/folder
```

This script:
- Shows first image with detected microbots
- Lets you adjust parameters interactively
- Processes remaining images with tuned parameters

### 2. Interactive Live Control (Recommended)

Run the modular control system with the GUI viewer:

```bash
# With real hardware
python scripts/run_autotacsi.py

# OR use direct viewer with CLI arguments
python scripts/run_live_viewer.py \
    --folder /path/to/nis/output \
    --calibration calibration.json

# With simulated hardware (for testing)
python scripts/run_live_viewer.py \
    --folder /path/to/test/images \
    --simulated \
    --tune-parameters
```

**Key Features:**
- Start detection immediately, enable stimulation when ready (GUI button)
- Toggle stimulation on/off during experiment without restarting
- Change stimulation rate independently of image acquisition rate
- Safe shutdown with signal handling
- Real-time parameter tuning via sliders
- Click to set target position
- Dual-channel display (fluorescence + brightfield)

**Configuration Options (run_live_viewer.py):**
```bash
# Detection parameters
--method {blob,contour,hough}  # Detection algorithm
--min-radius 15                # Min bot radius (pixels)
--max-radius 50                # Max bot radius (pixels)

# Stimulation parameters
--stim-interval 2.0            # Stimulate every N seconds
--stim-duration 100            # Laser pulse duration (ms)

# Target
--target-x 512.0               # Target X position (pixels)
--target-y 512.0               # Target Y position (pixels)

# Display
--show-stimulation             # Show stimulation points overlay
--show-threshold               # Show binary threshold image
--tune-parameters              # Enable parameter adjustment sliders

# Files
--pattern "*.tif"              # File pattern to watch
--log-folder /path/to/logs     # Save detection/stimulation CSV logs
```

## Development Workflow

The recommended workflow for developing with autoTACSI:

1. **Tune parameters** - Use `test_live_detection_tune.py` for interactive parameter adjustment on test images
2. **Calibrate the galvo system** - Run `calibrate_galvo.py` or use the GUI calibration workflow to establish voltage-to-pixel mapping
3. **Test with simulated hardware** - Use `run_live_viewer.py --simulated` to verify detection and control logic
4. **Test with real hardware** - Use `run_autotacsi.py` or `run_live_viewer.py` with calibration file
5. **Test & iterate** - Adjust parameters, tune detection, refine stimulation strategy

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
    device="Dev1",
    x_channel=24,     # analog output channel numbers (ao24, ao25, ao8)
    y_channel=25,
    laser_channel=8
)
# For testing without hardware, use GalvoControllerSimulated() instead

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

> **Software is not a laser interlock.** If the process is killed (Task Manager
> "End task", `kill -9`), crashes hard, or the computer loses power, no code runs
> and the DAQ card may hold its last output voltage, leaving the laser **on**.
> Use a hardware interlock or watchdog between the DAQ and the laser, keep an
> emergency-stop or key switch within reach, and follow your local laser safety rules.

### Limits
- **Galvos**: ±0.8V, **laser**: 0-5.0V. Anything outside raises `VoltageViolationError`
  and triggers an emergency stop
- **Pulse duration**: at most 1000 ms per pulse (`GalvoController.MAX_PULSE_MS`)

### Shutdown
- The laser is turned off and the galvos centered on normal exit, errors, Ctrl+C,
  termination signals, closing a window, and closing the Windows console
- `emergency_stop()` ends a running pulse and blocks all further output, from any
  thread, until `reset_emergency_stop()` is called
- If the DAQ rejects the "laser off" command, it is retried and a warning to switch the
  laser off by hand is printed
- During calibration the laser stays on until an image arrives, for at most 60 seconds per point

### Known limitation
Stimulation continues at the last detected position if new images stop arriving.
Stop stimulation before pausing image acquisition.

```python
from autoTACSI.hardware import GalvoController, VoltageViolationError

with GalvoController(device="Dev1") as galvo:  # always made safe on exit
    try:
        galvo.stimulate((0.5, 0.5), duration=100, power=0.1)  # volts, ms, volts
        galvo.move_to(1.0, 1.0)  # raises VoltageViolationError
    except VoltageViolationError as e:
        print(f"Safety violation: {e}")  # laser is already off
```

Run the safety tests (no hardware needed) with `pytest tests`.

## Architecture

### Overview

AutoTACSI v2 uses a **modular, decoupled architecture** that separates detection from stimulation. This design enables flexible experimental control and easy testing.

### Architectural Principles

1. **Separation of Concerns** - Each component has a single, well-defined responsibility
2. **Decoupled Timing** - Detection and stimulation operate at independent rates
3. **State Machine Control** - MasterCoordinator manages transitions and validates operations
4. **Thread Safety** - Safe concurrent access to shared state
5. **Future-Ready** - Infrastructure supports multi-bot tracking (Phase 2)

### Component Hierarchy

```
┌──────────────────────────────────────────────────────────┐
│  Script (run_autotacsi.py, run_live_viewer.py)          │
│  - Lightweight entry point                               │
│  - Parse args, create components, start system           │
└────────────────────┬─────────────────────────────────────┘
                     │
┌────────────────────▼─────────────────────────────────────┐
│  MasterCoordinator (State Machine + Orchestration)       │
│  ┌──────────────────────────────────────────────────┐    │
│  │ State:                                           │    │
│  │  - tracked_bots: List[TrackedMicrobot]          │    │
│  │  - current_image: np.ndarray                     │    │
│  │  - detection_running: bool                       │    │
│  │  - stimulation_running: bool                     │    │
│  └──────────────────────────────────────────────────┘    │
│                                                           │
│  Public API:                                              │
│  - start_detection(folder) / stop_detection()            │
│  - start_stimulation() / stop_stimulation()              │
│  - set_target() / set_stim_interval()                    │
│  - get_state() / get_tracked_bots()                      │
│                                                           │
│  NOTE: Pure orchestrator - NO hardware!                  │
└───────┬──────────────────────────────┬───────────────────┘
        │                              │
┌───────▼────────────────┐   ┌─────────▼─────────────────────────┐
│ DetectionCoordinator   │   │ StimulationCoordinator            │
│ (Image-Driven)         │   │ (Timer-Driven + Hardware Owner)   │
├────────────────────────┤   ├───────────────────────────────────┤
│ - FileWatcher          │   │ - Creates & owns GalvoController  │
│ - On new image:        │   │ - Threading.Timer                 │
│   1. Load image        │   │ - Every N seconds:                │
│   2. Detect bots       │   │   1. Get tracked bots             │
│   3. Calculate stim    │   │   2. Read stim voltages           │
│   4. Update Master     │   │   3. Actuate galvo                │
│                        │   │                                   │
│ NO hardware!           │   │ shutdown() closes galvo           │
└───────┬────────────────┘   └───────┬───────────────────────────┘
        │                            │
        │                    ┌───────▼───────────────────┐
        │                    │  GalvoController          │
        │                    │  (owned by Stim)          │
        │                    │  - Safety enforcement     │
        │                    │  - Singleton pattern      │
        │                    └───────────────────────────┘
        │
┌───────▼──────────────────────────────────────────────────┐
│  Base Layer (Pure Functions)                             │
│  - MicrobotDetector                                      │
│  - StimulationController                                 │
│  - GalvoTransform (calibration)                          │
│  - FileWatcher                                           │
└──────────────────────────────────────────────────────────┘
```

### Key Architectural Changes (v2 Refactoring)

#### Old Architecture (Tight Coupling)
```python
# Single MasterCoordinator did everything
def on_new_image(image_path):
    image = load(image_path)
    bots = detect(image)
    stim_point = calculate(bots[0])
    voltage = pixel_to_voltage(stim_point)
    galvo.stimulate(voltage)  # ← ALWAYS stimulates!
```

**Problems:**
- ❌ No way to run detection without stimulation
- ❌ Stimulation rate tied to image arrival rate
- ❌ Can't toggle stimulation on/off during experiment
- ❌ Hard to test detection independently
- ❌ Single-threaded, blocking

#### New Architecture (Decoupled)

```python
# DetectionCoordinator (runs when image arrives)
def on_new_image(image_path):
    image = load(image_path)
    bots = detect(image)
    for bot in bots:
        bot.stimulation_voltage = calculate_and_convert(bot)
    master.update_state(bots, image)  # Just update state!

# StimulationCoordinator (runs every 2 seconds, independent)
def stim_loop():
    while enabled:
        bots = master.get_tracked_bots()
        for bot in bots:
            if bot.stimulation_voltage:
                galvo.stimulate(bot.stimulation_voltage)
        time.sleep(interval)  # Fixed rate!
```

**Benefits:**
- ✅ Detection and stimulation fully decoupled
- ✅ Can run detection without stimulation (testing)
- ✅ Toggle stimulation on/off anytime
- ✅ Independent rates (images at variable fps, stim at fixed 2s)
- ✅ Thread-safe concurrent operation

### Data Flow

```
┌─────────────────┐
│  NIS Camera     │
│  Saves Image    │
└────────┬────────┘
         │
         ▼
┌─────────────────┐      ┌──────────────────────┐
│  FileWatcher    │─────▶│ DetectionCoordinator │
│  Detects File   │      │                      │
└─────────────────┘      │ 1. Load image        │
                         │ 2. Detect bots       │
                         │ 3. Calculate stim    │
                         │ 4. Convert to volts  │
                         └──────────┬───────────┘
                                    │
                                    ▼
                         ┌──────────────────────┐
                         │ MasterCoordinator    │
                         │                      │
                         │ State:               │
                         │  tracked_bots ─┐     │
                         │  stim_voltages │     │
                         └────────────────┼─────┘
                                          │
                         ┌────────────────┘
                         │
                         ▼
              ┌──────────────────────────┐
              │ StimulationCoordinator   │
              │                          │
              │ Timer (every 2s):        │
              │  1. Read voltages        │
              │  2. Actuate galvo        │
              └──────────┬───────────────┘
                         │
                         ▼
              ┌──────────────────────────┐
              │  GalvoController         │
              │  - Move galvo            │
              │  - Fire laser            │
              │  - Safety checks         │
              └──────────────────────────┘
```

### Component Details

#### MasterCoordinator
**Role:** State machine and orchestration (pure orchestrator - NO hardware!)

**Responsibilities:**
- Holds current system state (bots, images, flags)
- Owns sub-coordinators (detection, stimulation)
- Validates state transitions
- Provides thread-safe state access
- Enforces rules (e.g., can't stimulate without detection)

**Important:** MasterCoordinator does NOT own hardware! It's a pure orchestrator that delegates to sub-coordinators.

**API:**
```python
# Create coordinator with hardware config (passed to StimulationCoordinator)
hardware_config = {'device': 'Dev1', 'simulated': False}
coordinator = MasterCoordinator(
    detector=detector,
    controller=controller,
    hardware_config=hardware_config,  # ← Forwarded to StimulationCoordinator
    calibration=calibration,
    target=target
)

# Control
coordinator.start_detection(folder="/path/to/watch")
coordinator.start_stimulation()
coordinator.stop_stimulation()
coordinator.stop_detection()

# Configuration
coordinator.set_target(Position(x, y))
coordinator.set_stim_interval(2.0)

# State access
state = coordinator.get_state()
bots = coordinator.get_tracked_bots()

# Cleanup (calls stim_coord.shutdown() which closes galvo)
coordinator.shutdown()
```

#### DetectionCoordinator
**Role:** Image-driven detection pipeline

**Responsibilities:**
- Monitor folder via FileWatcher
- Detect microbots in each new image
- Calculate stimulation points (pixels)
- Convert to galvo voltages (via calibration)
- Update MasterCoordinator state
- **Does NOT stimulate** (that's StimulationCoordinator's job)

**Phase 1:** Takes first detection only (single-bot mode)
**Phase 2:** Will use MicrobotTracker for multi-bot tracking

#### StimulationCoordinator
**Role:** Timer-driven stimulation + Hardware owner

**Responsibilities:**
- **Creates and owns GalvoController** (the only component that uses it!)
- Run independent timer loop (configurable interval)
- Read current stimulation voltages from MasterCoordinator
- Actuate galvo/laser when enabled
- Support multiple modes (single bot, sequential, etc.)
- Clean shutdown with galvo closure and singleton release

**Key Features:**
- Completely decoupled from image arrival rate!
- Owns hardware because it's the only component that uses `galvo.stimulate()`
- Self-contained module with clear ownership model

#### TrackedMicrobot
**Role:** Stateful microbot object

```python
class TrackedMicrobot:
    id: int                      # Unique identifier
    position: Position           # Current position
    target: Position             # Target position
    stimulation_point: tuple     # Where to fire laser (pixels)
    stimulation_voltage: tuple   # Galvo voltage (vx, vy)
    enabled_for_stimulation: bool
```

**Phase 1:** Simple wrapper around detection results
**Phase 2:** Will track history, velocity, trajectory

### Rationale

#### Why Decouple Detection and Stimulation?

**Problem:** In biological experiments, you may want to:
1. Start detection to verify bot visibility
2. Tune detection parameters without stimulating
3. Change stimulation rate without restarting detection
4. Pause stimulation while continuing to track
5. Stimulate at fixed rate regardless of camera fps

**Solution:** Separate coordinators with independent control

#### Why Timer-Based Stimulation?

**Problem:** Image acquisition rate is variable and often faster than desired stimulation rate.

**Example:**
- Camera: 10 fps (image every 100ms)
- Desired stimulation: Every 2 seconds
- Old architecture: Would stimulate 10x per second!

**Solution:** StimulationCoordinator runs on independent timer

#### Why State Machine?

**Problem:** Need to prevent invalid operations:
- Can't stimulate without detection running
- Can't start detection twice
- Need clean shutdown sequence

**Solution:** MasterCoordinator validates all state transitions

#### Why StimulationCoordinator Owns the Galvo?

**Architectural Principle:** *"Ownership by actual user"*

**Analysis:**
- DetectionCoordinator: No hardware usage → No hardware ownership
- StimulationCoordinator: **Only component that calls `galvo.stimulate()`** → Should own galvo
- MasterCoordinator: Pure orchestrator → No hardware ownership

**Historical Context:**
The original v2 refactoring (commit b0b4777) split the monolithic MasterCoordinator into three components for separation of concerns. At that time, galvo was pragmatically left in MasterCoordinator for easier migration. A later refactoring completed the vision by moving galvo ownership to StimulationCoordinator, where it's actually used.

**Benefits:**
- **Clear ownership:** Hardware owned by component that uses it
- **Self-contained modules:** StimulationCoordinator is independently testable
- **Pure orchestration:** MasterCoordinator has no hardware concerns
- **Consistent pattern:** Matches CalibrationCoordinator (owns galvo because it uses it)

### Thread Safety

The architecture uses multiple threads:
- **FileWatcher thread** → DetectionCoordinator callback
- **Timer thread** → StimulationCoordinator loop
- **Main thread** → User interaction

**Protection:** MasterCoordinator uses `threading.Lock` for all state access

```python
with self.state_lock:
    self.tracked_bots = new_bots
    self.current_image = new_image
```

### Future: Multi-Bot Tracking (Phase 2)

The architecture is ready for multi-bot tracking:

**Current (Phase 1):**
```python
# DetectionCoordinator just takes first detection
if detections:
    bot = TrackedMicrobot(id=1, detection=detections[0])
    return [bot]
```

**Future (Phase 2):**
```python
# Add tracker in __init__
self.tracker = MicrobotTracker()

# Use tracker in on_new_image
tracked_bots = self.tracker.update(detections)  # Frame-to-frame association
return tracked_bots  # Multiple bots with persistent IDs
```

**No other code changes needed!** The rest of the architecture already supports `List[TrackedMicrobot]`.

## Advanced Features

### Dual-Channel Support

The system supports dual-channel imaging (fluorescence + brightfield) with automatic image pairing:

- **ImagePairBuffer** - Automatically matches NIS image pairs with `_c1` and `_c2` suffixes
- **Dual display** - Live viewer shows both channels side-by-side
- **Timeout handling** - Unpaired images are handled gracefully
- **Thread-safe buffering** - Safe concurrent image arrival

Example NIS output pattern:
```
image_001_c1.tif  (fluorescence channel)
image_001_c2.tif  (brightfield channel)
```

The system automatically pairs these and passes both to the detection coordinator.

### CSV Logging

When `--log-folder` is specified, the system logs comprehensive detection data:

**Log Format:**
```csv
timestamp,frame_number,bot_id,position_x,position_y,target_x,target_y,stim_point_x,stim_point_y,stim_voltage_x,stim_voltage_y
2025-12-12T14:23:45.123,1,1,512.5,487.3,500.0,500.0,506.2,493.7,0.15,-0.12
```

**Logged Data:**
- Detection timestamps
- Frame numbers
- Microbot IDs and positions
- Target positions
- Stimulation points (pixels)
- Galvo voltages

### Threshold Visualization

For parameter tuning, the system can display binary threshold images alongside the live feed:

```bash
python scripts/run_live_viewer.py \
    --folder /path/to/images \
    --show-threshold \
    --tune-parameters
```

This shows the intermediate thresholding step used by contour detection, making it easier to tune threshold values.

### Stimulation Modes

StimulationCoordinator supports multiple modes:

- **single** (default) - Stimulate only the first detected microbot
- **sequential** - Rapidly stimulate all detected microbots in sequence

```python
# Change mode at runtime
coordinator.set_stim_mode('sequential')
```

Phase 2 will add per-bot targeting and parallel multi-bot control.

## Image Format Support

The system handles multiple image formats automatically:

- **TIFF** (8-bit and 16-bit) - Primary format from Nikon NIS
- **PNG** (8-bit)
- **JPG** (8-bit)

16-bit images are automatically converted to 8-bit for processing.

## Known Limitations

- **Phase 1 implementation** - Currently in single-bot mode (first detected bot only)
  - Multi-bot tracking infrastructure is in place (Phase 2)
  - Only need to implement `MicrobotTracker` to enable multi-bot support
- **No trajectory prediction** - Stimulation is reactive, not predictive
- **Configuration persistence** - GUI settings not saved between sessions (folders, parameters)

## Future Enhancements

### Phase 2 (Multi-Bot Tracking)
- Implement `MicrobotTracker` for frame-to-frame bot association
- Per-bot target assignment and control
- Position history and velocity estimation
- Sequential and parallel multi-bot stimulation

### GUI Enhancements
- Configuration persistence (save/load window settings and parameters)
- Recent folders/files history
- Trajectory visualization (show bot paths over time)
- Position/velocity statistics overlay
- Experiment session recording and playback
- YAML-based configuration files for experiment presets

### Advanced Features
- Trajectory prediction and path planning
- Real-time performance metrics dashboard
- Automated testing suite
- Advanced calibration validation tools
- Integration with Micro-Manager for stage control

## Authors

- **Friedrich Demann** ([@fdemann](https://github.com/fdemann)), MicroRobotic Bioengineering Lab

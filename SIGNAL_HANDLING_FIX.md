# Critical Safety Fix: Signal Handling for Terminal Close

## Problem

When calibration is running and the terminal is closed (or the process receives SIGTERM/SIGHUP), the Python process terminates immediately **WITHOUT** running cleanup code. This means:

- **CRITICAL**: Laser stays ON if it was active during calibration
- Galvo mirrors remain at their last position instead of centering
- NI-DAQ tasks are not properly closed, potentially locking hardware

## Solution Implemented

Signal handlers have been added at **TWO LEVELS** to ensure maximum safety:

1. **Package level** - `CalibrationCoordinator` class (PRIMARY - protects ALL programs)
2. **Script level** - `calibrate_galvo.py` standalone script (SECONDARY - additional layer)

### Signals Handled

1. **SIGINT** (Ctrl+C) - User interrupt
2. **SIGTERM** (kill command) - Process termination
3. **SIGHUP** (terminal closed) - Terminal hangup

---

## Package-Level Protection (PRIMARY)

### File: `autoTACSI/calibration/calibration_coordinator.py`

**This is the main protection** that works regardless of how you use the calibration system. Whether you use the standalone script or import `CalibrationCoordinator` in your own program, you get automatic protection.

### How It Works

1. **Stores Original Handlers** (in `__init__`):
   ```python
   self._original_sigint = None
   self._original_sigterm = None
   self._original_sighup = None
   self._signal_handlers_installed = False
   ```

2. **Installs Handlers** (at start of `run_calibration()`):
   ```python
   self._install_signal_handlers()  # Before laser is used
   ```

3. **Emergency Shutdown** (when signal received):
   - Try `galvo.stop_continuous()` - turns off laser and centers galvos
   - Fallback: `galvo.safety_stop()` if first method fails
   - Last resort: Direct DAQ writes `laser_task.write(0.0)` and `galvo_task.write([0.0, 0.0])`
   - Restore original signal handlers
   - Exit cleanly

4. **Restores Handlers** (when calibration completes):
   ```python
   finally:
       self._uninstall_signal_handlers()  # Always restored
   ```

### Key Advantages

✓ **Automatic**: Any program using `CalibrationCoordinator` gets protection
✓ **Non-invasive**: Original signal handlers are saved and restored
✓ **Multi-layer fallback**: Three levels of safety if primary shutdown fails
✓ **No user action needed**: Works automatically when calibration starts

### Usage Example

```python
# Your main program
from autoTACSI.calibration import CalibrationCoordinator
from autoTACSI.hardware import GalvoController

galvo = GalvoController(device="Dev1", ...)
coordinator = CalibrationCoordinator(galvo, watch_folder="/data")

# Signal handlers are automatically installed and removed!
transform = coordinator.run_calibration()  # PROTECTED

# Original signal handlers are restored here
```

Even if the terminal is closed during `run_calibration()`, the laser will turn off!

---

## Script-Level Protection (SECONDARY)

### File: `scripts/calibrate_galvo.py`

Additional protection layer for the standalone calibration script. This provides redundancy in case the package-level protection fails.

### How It Works

1. **Global Controller Reference**:
   ```python
   _galvo_controller = None
   ```

2. **Signal Handler Function**:
   ```python
   def signal_handler(signum, frame):
       # Log the signal
       # Call galvo.close() to shutdown hardware
       # Fallback: direct DAQ writes if close() fails
       # Exit cleanly
   ```

3. **Pre-Registration** (before hardware init):
   ```python
   signal.signal(signal.SIGINT, signal_handler)
   signal.signal(signal.SIGTERM, signal_handler)
   signal.signal(signal.SIGHUP, signal_handler)
   ```

4. **Global Reference Update** (after hardware init):
   ```python
   _galvo_controller = galvo
   ```

### Key Features

✓ **Pre-initialization**: Handlers active before hardware is powered
✓ **Dual-layer cleanup**: `galvo.close()` with direct DAQ fallback
✓ **Clear feedback**: Console messages during emergency shutdown

---

## Safety Guarantees

### Multi-Layer Fallback

**Package Level** (`CalibrationCoordinator`):
1. `stop_continuous()` - standard shutdown
2. `safety_stop()` - emergency shutdown
3. Direct DAQ writes - last resort

**Script Level** (`calibrate_galvo.py`):
1. `galvo.close()` - standard cleanup
2. Direct DAQ writes - last resort

### Automatic Activation

- **Package level**: Installed when `run_calibration()` starts, removed when it finishes
- **Script level**: Registered before hardware initialization

### Handler Restoration

- **Package level**: Always restores original handlers (allows your program to continue)
- **Script level**: Exits process (no restoration needed)

### Visible Feedback

Both levels provide clear console output:
- Signal name received
- Shutdown progress
- Success/failure status

---

## Testing

### 1. Terminal Close (SIGHUP)

```bash
python scripts/calibrate_galvo.py --folder /tmp/test
# Close terminal window while laser is on
# Signal handler should run and turn off laser
```

### 2. Kill Command (SIGTERM)

```bash
# Terminal 1:
python scripts/calibrate_galvo.py --folder /tmp/test

# Terminal 2:
kill $(pgrep -f calibrate_galvo.py)
# Signal handler should run
```

### 3. Ctrl+C (SIGINT)

```bash
python scripts/calibrate_galvo.py --folder /tmp/test
# Press Ctrl+C during calibration
# Signal handler should run
```

### 4. In Your Own Program

```python
# Your program that uses CalibrationCoordinator
from autoTACSI.calibration import CalibrationCoordinator
# ... setup ...
coordinator.run_calibration()  # Automatically protected!
```

Close the terminal or kill the process - laser will still turn off!

---

## Files Modified

1. **autoTACSI/calibration/calibration_coordinator.py** - Package-level signal handling (PRIMARY)
2. **scripts/calibrate_galvo.py** - Script-level signal handling (SECONDARY)

## Files Added

1. **scripts/test_signal_handling.py** - Test script demonstrating signal handling
2. **SIGNAL_HANDLING_FIX.md** - This documentation

---

## Verification Checklist

When testing in the real environment:

- [ ] Terminal close during calibration turns off laser and centers galvos
- [ ] Kill command (SIGTERM) safely shuts down hardware
- [ ] Ctrl+C (SIGINT) safely shuts down hardware
- [ ] Console shows clear feedback when signal is received
- [ ] No DAQ task errors in subsequent runs (confirms proper cleanup)
- [ ] Signal handlers work when using `CalibrationCoordinator` from custom program
- [ ] Original signal handlers are restored after calibration completes

---

## Related Safety Features

This complements existing safety features in `GalvoController`:

- Voltage violation detection
- Emergency stop functionality
- Strict mode enforcement
- Voltage history logging
- Context manager support
- Destructor cleanup (`__del__`)

---

## Impact

This fix eliminates the **critical safety risk** of the laser remaining on when:
- Terminal is unexpectedly closed during calibration
- Process is killed while laser is active
- Program crashes during calibration

**Whether you use the standalone script OR import the package in your own program, you're protected!**

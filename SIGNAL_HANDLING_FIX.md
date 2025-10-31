# Critical Safety Fix: Signal Handling for Terminal Close

## Problem

When `calibrate_galvo.py` is running and the terminal is closed (or the process receives SIGTERM/SIGHUP), the Python process terminates immediately **WITHOUT** running cleanup code. This means:

- **CRITICAL**: Laser stays ON if it was active during calibration
- Galvo mirrors remain at their last position instead of centering
- NI-DAQ tasks are not properly closed, potentially locking hardware

## Solution Implemented

Added signal handlers to `scripts/calibrate_galvo.py` that intercept termination signals and ensure safe hardware shutdown.

### Signals Handled

1. **SIGINT** (Ctrl+C) - User interrupt
2. **SIGTERM** (kill command) - Process termination
3. **SIGHUP** (terminal closed) - Terminal hangup

### Implementation Details

#### 1. Global Controller Reference
```python
_galvo_controller = None  # Global reference for signal handlers
```

#### 2. Signal Handler Function
```python
def signal_handler(signum, frame):
    """Emergency shutdown when signal received"""
    # 1. Log the signal
    # 2. Call galvo.close() to turn off laser and center galvos
    # 3. Fallback: directly write 0V to laser and center galvos if close() fails
    # 4. Exit cleanly
```

#### 3. Handler Registration
Handlers are registered **BEFORE** hardware initialization:
```python
signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)
signal.signal(signal.SIGHUP, signal_handler)
```

#### 4. Global Reference Update
After creating the galvo controller:
```python
_galvo_controller = galvo  # Register for signal handlers
```

### Safety Guarantees

1. **Dual-layer cleanup**:
   - First tries `galvo.close()` (standard cleanup)
   - Falls back to direct DAQ task writes if close() fails

2. **Pre-initialization registration**:
   - Signal handlers are registered BEFORE hardware is initialized
   - Ensures handlers are ready as soon as hardware is active

3. **Visible feedback**:
   - Clear console output when signal is received
   - Status messages during cleanup process

### Testing

To test signal handling:

1. **Terminal close (SIGHUP)**:
   ```bash
   python scripts/calibrate_galvo.py --folder /tmp/test
   # Close terminal window
   # Signal handler should run and turn off laser
   ```

2. **Kill command (SIGTERM)**:
   ```bash
   # In terminal 1:
   python scripts/calibrate_galvo.py --folder /tmp/test

   # In terminal 2:
   kill $(pgrep -f calibrate_galvo.py)
   # Signal handler should run
   ```

3. **Ctrl+C (SIGINT)**:
   ```bash
   python scripts/calibrate_galvo.py --folder /tmp/test
   # Press Ctrl+C
   # Signal handler should run
   ```

## Files Modified

- `scripts/calibrate_galvo.py` - Added signal handlers and global controller reference

## Files Added

- `scripts/test_signal_handling.py` - Test script demonstrating signal handling
- `SIGNAL_HANDLING_FIX.md` - This documentation

## Verification Checklist

When testing in the real environment:

- [ ] Terminal close turns off laser and centers galvos
- [ ] Kill command (SIGTERM) safely shuts down hardware
- [ ] Ctrl+C (SIGINT) safely shuts down hardware
- [ ] Console shows clear feedback when signal is received
- [ ] No DAQ task errors in subsequent runs (confirms proper cleanup)

## Related Safety Features

This complements existing safety features in `GalvoController`:

- Voltage violation detection
- Emergency stop functionality
- Strict mode enforcement
- Voltage history logging
- Context manager support
- Destructor cleanup (`__del__`)

## Impact

This fix eliminates the **critical safety risk** of the laser remaining on when the terminal is unexpectedly closed during calibration.

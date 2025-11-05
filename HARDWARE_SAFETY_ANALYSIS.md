# Hardware Safety Analysis: Crash Scenarios

## Critical Safety Question

**"If the program crashes, is the galvo still closed properly (especially all voltages set to 0)?"**

This document analyzes what happens in different crash scenarios and identifies **gaps in safety coverage**.

---

## Current Safety Mechanisms

### 1. Signal Handlers ✅ (GalvoController)

**What they protect against:**
- `SIGINT` - Ctrl+C
- `SIGTERM` - `kill PID` command
- `SIGHUP` - Terminal/SSH disconnect

**How it works:**
```python
def _signal_handler(self, signum, frame):
    # Three-level safety fallback:
    # 1. Try safety_stop() (turns off laser, centers galvos)
    # 2. Try direct DAQ write (laser=0, galvos=0,0)
    # 3. Exit
```

**Protection level:** ✅ **GOOD** - Laser off, galvos centered

---

### 2. Python `__del__` Destructor ⚠️

**What it protects against:**
- Normal Python object cleanup
- Unhandled exceptions (maybe)

**How it works:**
```python
def __del__(self):
    try:
        self.close()  # Calls safety_stop + closes tasks
    except:
        pass
```

**Protection level:** ⚠️ **UNRELIABLE**
- `__del__` is **not guaranteed** to run
- May not run if process crashes hard
- May not run if circular references exist
- May run too late (after hardware driver unloaded)

---

### 3. Context Manager (`with` statement) ✅

**What it protects against:**
- Normal exit from `with` block
- Exceptions within `with` block

**How it works:**
```python
with GalvoController() as galvo:
    # ... work ...
# __exit__ always called, closes hardware
```

**Protection level:** ✅ **EXCELLENT** (if used)
- **Problem:** Currently not used in the codebase! Scripts create coordinator which creates galvo, no `with` statement

---

## Crash Scenario Analysis

### ✅ **PROTECTED** Scenarios

| Scenario | Signal | Handler Runs? | Laser Off? | Galvos 0? |
|----------|--------|---------------|------------|-----------|
| Ctrl+C | SIGINT | ✅ Yes | ✅ Yes | ✅ Yes |
| `kill PID` | SIGTERM | ✅ Yes | ✅ Yes | ✅ Yes |
| Terminal close | SIGHUP | ✅ Yes | ✅ Yes | ✅ Yes |
| SSH disconnect | SIGHUP | ✅ Yes | ✅ Yes | ✅ Yes |
| Python exception in finally block | N/A | ✅ Yes | ✅ Yes | ✅ Yes |

---

### ❌ **NOT PROTECTED** Scenarios

| Scenario | Signal | Handler Runs? | Laser Off? | Galvos 0? | Risk |
|----------|--------|---------------|------------|-----------|------|
| `kill -9 PID` | SIGKILL | ❌ No | ⚠️ Unknown | ⚠️ Unknown | **HIGH** |
| Segmentation fault | SIGSEGV | ❌ No | ⚠️ Unknown | ⚠️ Unknown | **HIGH** |
| Power loss | N/A | ❌ No | ⚠️ Unknown | ⚠️ Unknown | **CRITICAL** |
| Hardware crash | N/A | ❌ No | ⚠️ Unknown | ⚠️ Unknown | **HIGH** |
| Python hard crash | N/A | ❌ No | ⚠️ Unknown | ⚠️ Unknown | **HIGH** |
| Out of memory (OOM killer) | SIGKILL | ❌ No | ⚠️ Unknown | ⚠️ Unknown | **HIGH** |

---

## NI-DAQmx Default Behavior

### What happens to unreserved tasks after crash?

**NI-DAQmx behavior depends on configuration:**

1. **Default behavior (our current setup):**
   - Tasks are not explicitly reserved
   - No "allow regeneration = false" set
   - No "default output state" configured

2. **After process crash:**
   - DAQ driver **should** release tasks
   - Outputs **typically** go to tristate or hold last value
   - **NO GUARANTEE** of returning to 0V

3. **After power loss:**
   - Outputs depend on hardware default state
   - Most DAQ cards: outputs float or hold capacitive charge
   - **NOT SAFE** for laser control

---

## Current Risks

### 🔴 Critical Risk: Hard Crash While Laser Is On

**Scenario:**
```python
# Laser is on at full power
galvo.laser_on(power=5.0)  # 5V = 100% power
galvo.move_to(0.4, 0.4)    # Pointing at sample

# Process crashes (SIGKILL, segfault, power loss)
# ❌ Laser may stay on!
# ❌ Galvos may stay at (0.4, 0.4)!
```

**Consequences:**
- ❌ Laser stays on at full power
- ❌ Focused on same spot continuously
- ❌ Can burn/damage sample
- ❌ Can damage optics
- ❌ Safety hazard

### 🟡 Medium Risk: Galvo Damage

**Scenario:**
- Galvos positioned at max voltage (±0.8V)
- Process crashes
- Galvos stay at max position
- Mirror damage possible (not immediate, but sustained stress)

---

## What Protects Us Currently?

### 1. Stimulation Pattern ✅

**Current usage:**
```python
galvo.stimulate(position, duration=100)  # 100ms pulse
# Laser turns ON for 100ms then OFF automatically
```

**Why this helps:**
- Laser is only on for brief pulses (100ms)
- If crash happens during pulse, laser turns off after 100ms max
- Most crashes happen between pulses (laser already off)

**Risk window:** Only during the 100ms pulse

### 2. Continuous Stimulation (Calibration) ⚠️

**During calibration:**
```python
galvo.start_continuous(x, y, power)
# ❌ Laser stays on until stop_continuous() called!
# User takes image (several seconds)
galvo.stop_continuous()
```

**Risk:** If crash happens during calibration, laser stays on until:
- Signal handler runs (SIGINT/SIGTERM/SIGHUP) ✅
- DAQ driver timeout (if any)
- Hardware failsafe (if any)

---

## Recommended Safety Improvements

### Priority 1: Hardware Watchdog ⚠️ **CRITICAL**

**Problem:** Software can't protect against `kill -9` or power loss

**Solution:** Add hardware-level watchdog timer

```python
# Pseudo-code concept
def _initialize(self):
    # Create tasks
    self._galvo_task = nidaqmx.Task()

    # Configure hardware watchdog (if supported by DAQ card)
    self._galvo_task.timing.cfg_implicit_timing(
        sample_mode=nidaqmx.constants.AcquisitionType.CONTINUOUS,
        samps_per_chan=1000
    )

    # Set tristate on timeout
    self._galvo_task.do_channels[0].do_tristate_on_timeout = True

    # Or use hardware counter to auto-disable outputs
    # if no write occurs within timeout period
```

**Hardware options:**
1. **DAQ card with watchdog support** - Check if NI-DAQ supports this
2. **External hardware interlock** - Physical watchdog circuit
3. **TTL enable line** - Software must pulse to keep laser enabled

### Priority 2: Default Output State Configuration

**Add on task creation:**
```python
def _initialize(self):
    # Create laser task
    self._laser_task = nidaqmx.Task()
    self._laser_task.ao_channels.add_ao_voltage_chan(
        f"{self.device}/ao{self.laser_channel}",
        min_val=0.0,
        max_val=self.laser_max
    )

    # Set default output state (when task is cleared/stopped)
    # This ensures 0V on cleanup
    try:
        self._laser_task.write(0.0, auto_start=True)
        # Configure to return to 0V on stop
        # (API varies by DAQ model)
    except:
        print("Warning: Could not configure default output state")
```

### Priority 3: Maximum Pulse Duration Enforcement

**Add safety timeout in stimulate():**
```python
def stimulate(self, position: Tuple[float, float], duration: float = 100,
              power: Optional[float] = None):
    # Enforce maximum duration
    MAX_DURATION = 1000  # 1 second absolute max
    if duration > MAX_DURATION:
        raise ValueError(f"Duration {duration}ms exceeds safety limit {MAX_DURATION}ms")

    # Use threading.Timer as backup
    safety_timer = threading.Timer(duration/1000.0 + 0.5, self.laser_off)
    safety_timer.start()

    try:
        # Normal stimulation
        self.move_to(x, y)
        self.laser_on(power)
        time.sleep(duration / 1000.0)
        self.laser_off()
    finally:
        safety_timer.cancel()  # Cancel if normal path completes
```

### Priority 4: Physical Hardware Interlock ⚠️ **HIGHLY RECOMMENDED**

**External safety circuit:**
```
Computer DAQ → Safety Interlock → Laser/Galvo

Safety Interlock:
- Requires heartbeat signal from software
- If heartbeat stops for >500ms, disable all outputs
- Cannot be bypassed by software
- Physical reset button required
```

**Implementation:**
- Use microcontroller (Arduino, etc.) as interlock
- Software sends heartbeat every 100ms
- Microcontroller controls relay to laser/galvo power
- Loss of heartbeat → relay opens → outputs disabled

### Priority 5: Add Task Reservation

**Reserve tasks to prevent conflicts:**
```python
def _initialize(self):
    self._galvo_task = nidaqmx.Task()

    # Reserve task (prevents other processes from interfering)
    self._galvo_task.control(nidaqmx.constants.TaskMode.TASK_RESERVE)

    # Add channels...
```

---

## Comparison with Current State

| Safety Feature | Current | Recommended | Improvement |
|----------------|---------|-------------|-------------|
| Signal handlers (SIGINT/TERM/HUP) | ✅ Yes | ✅ Keep | - |
| Python __del__ | ⚠️ Unreliable | ❌ Don't rely on | - |
| Context manager support | ✅ Available | ✅ USE IT | Must use `with` |
| Hardware watchdog | ❌ No | ⚠️ **ADD** | Critical |
| Default output state | ❌ No | ✅ Add | Important |
| Max pulse duration | ❌ No | ✅ Add | Important |
| Physical interlock | ❌ No | ⚠️ **ADD** | Critical |
| Task reservation | ❌ No | ✅ Add | Nice to have |

---

## Immediate Actions

### 1. Use Context Manager (Easy, No Hardware Change)

**Update MasterCoordinator to use context manager internally:**

```python
class MasterCoordinator:
    def _create_galvo(self, hardware_config):
        # Current: Returns galvo
        # Better: Enter context
        if hardware_config.get('simulated'):
            galvo = GalvoControllerSimulated()
        else:
            galvo = GalvoController(device=hardware_config.get('device'))

        # Enter context immediately
        galvo.__enter__()
        return galvo

    def shutdown(self):
        # Stop coordinators...

        # Exit context (guaranteed cleanup)
        if self.galvo:
            self.galvo.__exit__(None, None, None)
```

**OR simpler: Just ensure close() is robust**

The current implementation is actually pretty good - `close()` calls `safety_stop()` which turns off laser and centers galvos. The issue is ensuring it runs.

### 2. Add Maximum Pulse Duration Check

**Update stimulate():**
```python
def stimulate(self, position, duration=100, power=None):
    # Safety check
    if duration > 1000:  # 1 second max
        raise ValueError(f"Duration {duration}ms exceeds safety limit")

    # Rest of implementation...
```

### 3. Add Startup Self-Test

**Verify hardware returns to safe state:**
```python
def _initialize(self):
    # Create tasks
    # ...

    # Self-test: verify outputs are 0
    self.move_to(0.0, 0.0)
    self.laser_off()
    time.sleep(0.1)

    # If DAQ supports readback, verify
    # current_state = self._laser_task.read()
    # assert current_state == 0.0, "Laser not at 0V!"
```

---

## Hardware Recommendations for Production

### Minimum Viable Safety (Software + Basic Hardware)
1. ✅ Keep signal handlers
2. ✅ Add max pulse duration (1s limit)
3. ✅ Configure default output state (0V on task clear)
4. ✅ Use context manager pattern
5. ⚠️ **Add physical E-STOP button** (manual override)

### Recommended Safety (Better Hardware Interlock)
1. All of the above, PLUS:
2. ⚠️ **External watchdog circuit** (heartbeat required)
3. ⚠️ **Physical relay between DAQ and laser/galvo**
4. ✅ Power-on self-test
5. ✅ Laser key switch

### Production Safety (Laser Lab Standard)
1. All of the above, PLUS:
2. ⚠️ **Laser interlock system** (door switches, etc.)
3. ⚠️ **Beam dump when idle**
4. ⚠️ **Redundant hardware watchdog**
5. ✅ Calibrated power meter monitoring
6. ✅ Temperature monitoring
7. ✅ Audit logging

---

## Testing Safety Mechanisms

### Test Scenarios

```bash
# 1. Test signal handlers
python run_autotacsi.py
# While running, press Ctrl+C
# Verify: "Emergency shutdown" message appears
# Verify: Laser off, galvos centered

# 2. Test SIGTERM
python run_autotacsi.py &
PID=$!
kill $PID
# Verify: Emergency shutdown triggered

# 3. Test SIGHUP
python run_autotacsi.py
# Close terminal window
# Verify: Process exits cleanly

# 4. Test SIGKILL (DANGER - Cannot be caught!)
python run_autotacsi.py &
PID=$!
kill -9 $PID
# ❌ NO CLEANUP POSSIBLE
# Check hardware state manually!
```

---

## Conclusion

### Current State: ⚠️ **PARTIAL PROTECTION**

**Protected against:**
✅ Normal shutdown
✅ Ctrl+C
✅ kill (SIGTERM)
✅ Terminal close
✅ SSH disconnect

**NOT protected against:**
❌ kill -9 (SIGKILL)
❌ Segmentation fault
❌ Power loss
❌ Hardware crash
❌ Out of memory

### Risk Assessment

**For Research/Development:** ⚠️ **ACCEPTABLE** with caution
- Brief pulses (100ms) limit exposure
- Manual monitoring during experiments
- Signal handlers catch most cases

**For Production/Automated:** ❌ **INSUFFICIENT**
- Need hardware watchdog
- Need physical interlock
- Need redundant safety

### Recommendations

**Immediate (Software only):**
1. ✅ Add max pulse duration limit
2. ✅ Use context manager pattern
3. ✅ Add startup self-test
4. ⚠️ Document risks clearly

**Near-term (Hardware + Software):**
1. ⚠️ Add external watchdog circuit
2. ⚠️ Add physical E-STOP button
3. ⚠️ Configure DAQ default states

**Long-term (Production):**
1. ⚠️ Full laser interlock system
2. ⚠️ Redundant hardware safety
3. ⚠️ Compliance with laser safety standards

---

## References

- NI-DAQmx documentation: Output task behavior on crash
- Python signal handling limitations
- Laser safety standards (IEC 60825-1)
- Laboratory laser safety guidelines

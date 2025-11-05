# Detailed Comparison: Option 1 vs Option 2

## Context: Current Architecture

Based on README.md (lines 492-792), autoTACSI uses a **modular, decoupled architecture** with these principles:

1. **Separation of Concerns** - Each component has single responsibility
2. **Decoupled Timing** - Detection and stimulation operate independently
3. **State Machine Control** - MasterCoordinator manages transitions
4. **Thread Safety** - Safe concurrent access
5. **Future-Ready** - Infrastructure for multi-bot tracking

### Current Component Hierarchy

```
┌────────────────────────────────────────────┐
│  Script (run_autotacsi.py)                 │
│  - Creates galvo                           │
│  - Creates MasterCoordinator(galvo=galvo)  │ ← Galvo passed in
│  - Holds reference to both                 │ ← Duplicate reference!
└────────────┬───────────────────────────────┘
             │
┌────────────▼───────────────────────────────┐
│  MasterCoordinator                         │
│  - Owns DetectionCoordinator               │ ← Already owns sub-coordinators!
│  - Owns StimulationCoordinator             │
│  - Receives galvo as parameter             │ ← But doesn't own galvo
└────────────────────────────────────────────┘
```

**The Problem:** Script creates galvo → passes to MasterCoordinator → both hold references

---

## Option 1: Coordinator Ownership Pattern

### Concept
**MasterCoordinator owns and manages galvo lifecycle**, just like it already owns DetectionCoordinator and StimulationCoordinator.

### Implementation

```python
class MasterCoordinator:
    """State machine + orchestration + resource ownership."""

    def __init__(self, detector, controller, calibration, target,
                 hardware_config=None):
        """
        Args:
            detector: MicrobotDetector instance
            controller: StimulationController instance
            calibration: GalvoTransform instance
            target: Position instance
            hardware_config: dict with {'device': 'Dev1', 'simulated': False}
        """
        self.detector = detector
        self.controller = controller
        self.calibration = calibration
        self.target = target

        # Create and OWN galvo (instead of receiving it)
        if hardware_config and hardware_config.get('simulated', False):
            from autoTACSI.hardware import GalvoControllerSimulated
            self.galvo = GalvoControllerSimulated()
        else:
            from autoTACSI.hardware import GalvoController
            device = hardware_config.get('device', 'Dev1') if hardware_config else 'Dev1'
            self.galvo = GalvoController(device=device)

        # Create sub-coordinators (already owns these)
        self.detection_coordinator = DetectionCoordinator(...)
        self.stimulation_coordinator = StimulationCoordinator(...)

    def shutdown(self):
        """Coordinator manages cleanup of ALL its resources."""
        # Stop sub-coordinators
        if self.detection_coordinator:
            self.detection_coordinator.stop()
        if self.stimulation_coordinator:
            self.stimulation_coordinator.stop()

        # Close hardware (coordinator owns this)
        if self.galvo:
            self.galvo.close()
            self.galvo = None

        print("MasterCoordinator shutdown complete")
```

### Usage in Application

```python
class AutoTACSIApplication:
    def __init__(self):
        self.coordinator = None  # ✓ Single reference
        # No self.galvo!

    def _on_start_detection(self, config):
        # Create coordinator with hardware config
        hardware_config = {
            'device': config['hardware_device'],
            'simulated': config['use_simulated']
        }

        self.coordinator = MasterCoordinator(
            detector=detector,
            controller=controller,
            calibration=calibration,
            target=target,
            hardware_config=hardware_config  # ← Coordinator creates galvo internally
        )

        # No galvo reference in application!

    def _on_viewer_closed(self):
        """Cleanup is simple and safe."""
        if self.coordinator:
            self.coordinator.shutdown()  # ← Handles everything
        self.coordinator = None
```

### Pros

1. ✅ **Consistent with existing architecture**
   - MasterCoordinator already owns DetectionCoordinator and StimulationCoordinator
   - Galvo is just another resource it manages
   - Natural extension of current design

2. ✅ **Single source of truth**
   - Only coordinator holds galvo reference
   - No duplicate references
   - Can't get out of sync

3. ✅ **Simpler cleanup**
   - Call `coordinator.shutdown()` and you're done
   - Coordinator handles all its resources
   - No manual reference clearing

4. ✅ **Better encapsulation**
   - Application doesn't need to know about galvo
   - Coordinator abstracts hardware details
   - Easier to test (mock coordinator, not individual pieces)

5. ✅ **Thread safety preserved**
   - All resource access goes through coordinator
   - Existing lock patterns still work
   - No new synchronization needed

### Cons

1. ❌ **Changes public API**
   - MasterCoordinator constructor signature changes
   - Scripts need to pass `hardware_config` instead of `galvo` object
   - Breaking change for existing code

2. ❌ **Less flexible for advanced use cases**
   - What if you want to share galvo between multiple coordinators?
   - What if you need direct galvo access for debugging?
   - Coordinator completely owns the lifecycle

3. ❌ **Harder to access galvo directly**
   - Need `coordinator.galvo` instead of just `galvo`
   - More indirection
   - Tighter coupling to coordinator

### Impact on Existing Code

**Files that need changes:**
- `scripts/run_autotacsi.py` - Change coordinator creation
- `scripts/run_live_viewer.py` - Change coordinator creation
- `scripts/run_live_control.py` - Change coordinator creation
- `autoTACSI/live/master_coordinator.py` - Change `__init__` and add `shutdown()`
- `autoTACSI/gui/startup_window.py` - Change coordinator creation in calibration

**Files that DON'T need changes:**
- All detection/stimulation logic (unchanged)
- GalvoController itself (unchanged)
- Base layer components (unchanged)

---

## Option 2: Context Manager Pattern

### Concept
Use Python's **context manager protocol** (`with` statement) to guarantee cleanup via language-level guarantees.

### Implementation

```python
class GalvoContext:
    """
    Context manager for galvo lifecycle.

    Guarantees cleanup via Python's __exit__ protocol.
    """

    def __init__(self, hardware_config=None):
        """
        Args:
            hardware_config: dict with {'device': 'Dev1', 'simulated': False}
        """
        self.hardware_config = hardware_config or {}
        self.galvo = None
        self.coordinator = None

    def __enter__(self):
        """Create galvo when entering context."""
        if self.hardware_config.get('simulated', False):
            from autoTACSI.hardware import GalvoControllerSimulated
            self.galvo = GalvoControllerSimulated()
        else:
            from autoTACSI.hardware import GalvoController
            device = self.hardware_config.get('device', 'Dev1')
            self.galvo = GalvoController(device=device)

        return self  # Return context object

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Guaranteed cleanup when exiting context."""
        # Cleanup coordinator if it exists
        if self.coordinator:
            try:
                self.coordinator.shutdown()
            except Exception as e:
                print(f"Error shutting down coordinator: {e}")

        # Always cleanup galvo
        if self.galvo:
            try:
                self.galvo.close()
                print("✓ Galvo closed via context manager")
            except Exception as e:
                print(f"✗ Error closing galvo: {e}")
            finally:
                self.galvo = None

        return False  # Don't suppress exceptions

    def create_coordinator(self, detector, controller, calibration, target, **kwargs):
        """
        Create MasterCoordinator within this context.

        Coordinator will be automatically cleaned up on context exit.
        """
        self.coordinator = MasterCoordinator(
            detector=detector,
            controller=controller,
            galvo=self.galvo,  # ← Pass galvo from context
            calibration=calibration,
            target=target,
            **kwargs
        )
        return self.coordinator
```

### Usage in Application (Synchronous)

```python
def main():
    """Example: Synchronous script using context manager."""

    # Configuration
    hardware_config = {'device': 'Dev1', 'simulated': False}

    # Use context manager for guaranteed cleanup
    with GalvoContext(hardware_config) as ctx:
        # Create components
        detector = MicrobotDetector(...)
        controller = StimulationController()
        calibration = GalvoTransform.load('calibration.json')
        target = Position(512, 512)

        # Create coordinator within context
        coordinator = ctx.create_coordinator(
            detector=detector,
            controller=controller,
            calibration=calibration,
            target=target
        )

        # Run experiment
        coordinator.start_detection('/path/to/watch')
        coordinator.start_stimulation()

        # Do work...
        input("Press Enter to stop...")

    # ← Automatic cleanup happens here!
    # Python guarantees __exit__ is called, even if exception occurs

    print("Cleanup complete, ready for new experiment")
```

### Usage in GUI Application (Asynchronous)

**Challenge:** GUI apps need long-lived objects across user interactions, not scoped to a single `with` block.

**Solution:** Store context in application state, manually manage entry/exit:

```python
class AutoTACSIApplication:
    def __init__(self):
        self.galvo_context = None  # Context manager instance
        self.coordinator = None

    def _on_start_detection(self, config):
        """Start detection - enter galvo context."""
        try:
            # Create and enter context
            hardware_config = {
                'device': config['hardware_device'],
                'simulated': config['use_simulated']
            }
            self.galvo_context = GalvoContext(hardware_config)
            self.galvo_context.__enter__()  # ← Manually call __enter__

            # Create coordinator
            self.coordinator = self.galvo_context.create_coordinator(
                detector=detector,
                controller=controller,
                calibration=calibration,
                target=target
            )

            # Start detection
            self.coordinator.start_detection(...)

        except Exception as e:
            # Cleanup on error
            if self.galvo_context:
                self.galvo_context.__exit__(type(e), e, e.__traceback__)
            raise

    def _on_viewer_closed(self):
        """Cleanup - exit galvo context."""
        if self.galvo_context:
            # Manually call __exit__ (guaranteed cleanup)
            self.galvo_context.__exit__(None, None, None)
            self.galvo_context = None
        self.coordinator = None
```

### Pros

1. ✅ **Python language guarantees**
   - `__exit__` ALWAYS called, even if exception/signal/etc.
   - Built-in to Python's execution model
   - No way to "forget" cleanup

2. ✅ **Explicit lifecycle boundaries**
   - `with` block makes scope crystal clear
   - Easy to see where resources are active
   - Self-documenting code

3. ✅ **Exception safety**
   - Cleanup happens even if code raises exception
   - Can inspect exception type in `__exit__`
   - Can choose to suppress or re-raise

4. ✅ **Familiar pattern**
   - Python developers know `with` statement
   - Similar to `open()`, `threading.Lock()`, etc.
   - Standard practice in Python

5. ✅ **Composable**
   - Can nest contexts: `with GalvoContext() as ctx1, OtherContext() as ctx2:`
   - Multiple resources managed cleanly
   - Standard Python patterns apply

### Cons

1. ❌ **Awkward for GUI applications**
   - GUIs need long-lived objects across user interactions
   - Can't scope to single `with` block
   - Requires manual `__enter__/__exit__` calls (defeats purpose!)

2. ❌ **More boilerplate**
   - Need to create context class
   - Need to pass context around
   - Extra layer of abstraction

3. ❌ **Less natural for this architecture**
   - Doesn't fit the coordinator-centric design
   - Adds another concept (context) on top of coordinator
   - Coordinator already manages state/lifecycle

4. ❌ **Manual management in GUI = same problems**
   - If you call `__enter__/__exit__` manually, you lose the guarantees
   - Back to "did we remember to call __exit__?" problem
   - Same risk of forgetting as current code

### Impact on Existing Code

**Files that need changes:**
- Create new `autoTACSI/contexts/galvo_context.py`
- `scripts/run_autotacsi.py` - Use context manager (manual or via helper)
- `scripts/run_live_viewer.py` - Wrap in `with` block (easier, it's synchronous)
- `scripts/run_live_control.py` - Wrap in `with` block (easier, it's synchronous)
- `autoTACSI/gui/startup_window.py` - Manual context management

**Complexity:** Higher than Option 1

---

## Architecture Analysis

### How Each Option Fits the Design Principles

#### Separation of Concerns

**Option 1 (Coordinator Ownership):**
- ✅ **Better** - Coordinator owns all resources it orchestrates
- Galvo is a resource like DetectionCoordinator/StimulationCoordinator
- Clean responsibility boundaries

**Option 2 (Context Manager):**
- ⚠️ **Neutral** - Adds new "context" concept
- Context manages hardware, coordinator manages logic
- Split responsibility (is this better or worse?)

#### Decoupled Timing

**Option 1:** ✅ No impact - timing logic unchanged

**Option 2:** ✅ No impact - timing logic unchanged

#### State Machine Control

**Option 1 (Coordinator Ownership):**
- ✅ **Better** - Coordinator controls all state, including hardware
- Shutdown is just another state transition
- Consistent with existing patterns

**Option 2 (Context Manager):**
- ⚠️ **More Complex** - Hardware lifecycle separate from state machine
- Context owns galvo, coordinator owns state
- Two lifecycle managers instead of one

#### Thread Safety

**Option 1:** ✅ Coordinator lock protects galvo access

**Option 2:** ⚠️ Need separate synchronization for context/galvo

#### Future-Ready (Multi-Bot)

**Option 1 (Coordinator Ownership):**
- ✅ **Better** - If you need multiple galvos for multi-bot, coordinator can manage them
- Natural extension: `self.galvos: List[GalvoController]`

**Option 2 (Context Manager):**
- ⚠️ **Harder** - Would need `MultiGalvoContext` or complex nesting
- Less flexible for future expansion

---

## Recommendation

### For autoTACSI: **Option 1 (Coordinator Ownership)**

**Rationale:**

1. **Consistent with existing architecture**
   - MasterCoordinator already owns DetectionCoordinator and StimulationCoordinator
   - Galvo is just another managed resource
   - No new concepts introduced

2. **Fits the state machine model**
   - Hardware lifecycle is part of coordinator state
   - `shutdown()` is a state transition
   - Clean, predictable behavior

3. **Better for GUI applications**
   - No manual `__enter__/__exit__` calls
   - Natural ownership model
   - Easier to reason about

4. **Simpler implementation**
   - Fewer lines of code
   - No new classes/patterns
   - Less cognitive overhead

5. **Future-ready**
   - Easy to extend for multi-galvo scenarios
   - Coordinator can manage multiple hardware resources
   - Scales naturally

### When to Use Option 2 (Context Manager)

Context managers are **excellent** for:

1. **Synchronous scripts** (run, do work, exit)
   - Example: `calibrate_galvo.py`
   - Example: One-off data processing scripts
   - Clear begin/end lifecycle

2. **Nested resource management**
   - Example: Multiple independent hardware devices
   - Example: File + network + hardware all need cleanup
   - Compose via `with` statement

3. **Library code**
   - When you're providing a utility for others
   - Users expect `with` pattern
   - Standard Python convention

**Not ideal for:**
- Long-lived GUI applications (like autoTACSI)
- State machine architectures
- Already complex coordinator patterns

---

## Hybrid Approach (Best of Both?)

You could use **Option 1 for the main architecture** and **Option 2 for specific scripts**:

```python
# In MasterCoordinator: Option 1
class MasterCoordinator:
    def __init__(self, ..., hardware_config):
        self.galvo = self._create_galvo(hardware_config)

    def shutdown(self):
        if self.galvo:
            self.galvo.close()

# In calibrate_galvo.py: Option 2 (simpler script)
def main():
    with GalvoContext(hardware_config) as ctx:
        galvo = ctx.galvo
        coordinator = CalibrationCoordinator(galvo, ...)
        coordinator.run_calibration()
    # Auto cleanup!

# In run_autotacsi.py: Option 1 (complex GUI)
class AutoTACSIApplication:
    def _on_start_detection(self, config):
        self.coordinator = MasterCoordinator(..., hardware_config=config)

    def _on_viewer_closed(self):
        self.coordinator.shutdown()
```

**Benefits:**
- Simple scripts use simple pattern (context manager)
- Complex GUI uses ownership pattern
- Each tool fits its use case

---

## Migration Path

If you choose Option 1, here's the migration strategy:

### Phase 1: Add `shutdown()` to MasterCoordinator (Non-Breaking)
```python
class MasterCoordinator:
    def shutdown(self):
        """New method - cleanup all resources."""
        if self.detection_coordinator:
            self.detection_coordinator.stop()
        if self.stimulation_coordinator:
            self.stimulation_coordinator.stop()
        if self.galvo:
            self.galvo.close()
            self.galvo = None
```

**Change scripts to use it:**
```python
# Before
coordinator.galvo = None
galvo.close()

# After
coordinator.shutdown()  # ← Much simpler!
```

### Phase 2: Move galvo creation into MasterCoordinator (Breaking)
```python
class MasterCoordinator:
    def __init__(self, detector, controller, calibration, target,
                 hardware_config=None):  # ← New parameter
        # Create galvo internally
        self.galvo = self._create_galvo(hardware_config)
        # ... rest of init
```

**Update all scripts:**
```python
# Before
galvo = GalvoController(device='Dev1')
coordinator = MasterCoordinator(..., galvo=galvo)

# After
hardware_config = {'device': 'Dev1', 'simulated': False}
coordinator = MasterCoordinator(..., hardware_config=hardware_config)
```

### Phase 3: Deprecate old API
- Add deprecation warning if `galvo` parameter is passed
- Update documentation
- Remove `galvo` parameter in next major version

---

## Conclusion

For autoTACSI's architecture:

| Criterion | Option 1 (Ownership) | Option 2 (Context Manager) |
|-----------|---------------------|---------------------------|
| Consistency with architecture | ✅ Excellent | ⚠️ Adds new concept |
| Simplicity | ✅ Simple | ⚠️ More complex |
| GUI suitability | ✅ Natural | ❌ Awkward (manual calls) |
| Exception safety | ✅ Good (via shutdown) | ✅ Excellent (language guarantee) |
| Thread safety | ✅ Coordinator lock | ⚠️ Need separate sync |
| Future extensibility | ✅ Easy to extend | ⚠️ Harder for multi-resource |
| Python idioms | ✅ OOP ownership | ✅ Context manager pattern |
| Migration effort | ⚠️ Medium (API change) | ❌ High (new abstractions) |

**Verdict:** **Option 1 (Coordinator Ownership)** is the better fit for autoTACSI.

**Implementation Priority:**
1. ✅ Immediate: Current fix (variable initialization, proper checks) - **Done**
2. 🔄 Short-term: Add `MasterCoordinator.shutdown()` method - **Recommended next step**
3. 📅 Long-term: Move galvo creation into coordinator - **Consider for v0.3**

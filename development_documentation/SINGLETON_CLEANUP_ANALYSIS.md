# GalvoController Singleton Cleanup Analysis

## Question 1: Why didn't the prior commit fix the issue?

### The Prior Fix (commit c0237e8)

The previous commit added this cleanup code to `startup_window.py`:

```python
finally:
    try:
        if 'coordinator' in locals() and coordinator is not None:
            coordinator.galvo = None
        galvo.close()
    except:
        pass
```

### Critical Bugs

**Bug 1: Uninitialized Variables**
```python
def _run_calibration(self):
    # ... NO initialization here ...
    try:
        galvo = GalvoController(...)  # Created inside try block
        coordinator = CalibrationCoordinator(...)
    finally:
        galvo.close()  # ❌ NameError if exception before galvo creation!
```

If an exception occurred during:
- Hardware detection
- GalvoController creation
- CalibrationCoordinator creation

Then `galvo` wouldn't exist in the finally block → `NameError`

**Bug 2: Silent Error Swallowing**
```python
except:
    pass  # ❌ Silently hides NameError and other exceptions!
```

The bare `except: pass` caught the `NameError` and hid it, making it appear like cleanup succeeded when it actually failed.

**Bug 3: Unreliable `locals()` Check**
```python
if 'coordinator' in locals() and coordinator is not None:
```

The `'coordinator' in locals()` pattern is unreliable in finally blocks due to:
- Python's scoping quirks
- Optimization behaviors
- Better to just initialize and check for None

### Result

The singleton `GalvoController._instance` remained set because:
1. `galvo.close()` raised `NameError` (galvo doesn't exist)
2. `except: pass` silently caught it
3. Singleton cleanup never happened
4. Next instantiation fails: "GalvoController instance already exists!"

---

## Question 2: Risk of clearing variables while galvo is still instantiated?

### YES - This is a Real Risk!

Current cleanup pattern:
```python
coordinator.galvo = None  # Step 1: Clear reference
galvo.close()             # Step 2: Close and release singleton
```

**Race condition scenarios:**

#### Scenario A: close() Fails
```python
coordinator.galvo = None  # ✓ Reference cleared
galvo.close()             # ❌ Exception (hardware error, DAQ issue)
# Result: coordinator has no galvo, but singleton still exists!
```

#### Scenario B: Exception Between Lines
```python
coordinator.galvo = None  # ✓ Reference cleared
# ❌ Signal/interrupt here
galvo.close()             # Never reached
# Result: coordinator has no galvo, but singleton still exists!
```

#### Scenario C: Multiple References
```python
# In run_autotacsi.py:
self.galvo = galvo              # Reference 1
self.coordinator.galvo = galvo  # Reference 2

# Cleanup:
self.coordinator.galvo = None   # Clear reference 2
self.galvo.close()              # But self.galvo still exists!
```

### Consequences

- **Silent state corruption**: coordinator thinks galvo is gone, but it's not
- **Memory leak**: galvo object persists but is inaccessible
- **Singleton deadlock**: Can't create new instances
- **Hardware safety risk**: Hardware might stay active without proper shutdown

---

## Question 3: Can we tie everything to the object?

### YES - This Would Be Much Safer!

### Current Architecture (Problematic)
```python
class AutoTACSIApplication:
    def __init__(self):
        self.coordinator = None  # Holds galvo reference
        self.galvo = None        # DUPLICATE reference!

    def _on_start_detection(self, config):
        self.galvo = GalvoController()
        self.coordinator = MasterCoordinator(galvo=self.galvo)
        # Now galvo exists in TWO places!

    def _on_viewer_closed(self):
        self.coordinator.galvo = None  # Clear one
        self.galvo.close()             # Close via other
        self.galvo = None              # Clear other
```

**Problems:**
- Two sources of truth
- Easy to get out of sync
- Complex cleanup logic
- Prone to order-of-operations bugs

### Proposed Architecture (Single Source of Truth)

#### Option 1: Coordinator Owns Galvo
```python
class AutoTACSIApplication:
    def __init__(self):
        self.coordinator = None  # ✓ Only reference

    def _on_start_detection(self, config):
        galvo = GalvoController()
        self.coordinator = MasterCoordinator(galvo=galvo)
        # galvo is only accessible via coordinator

    def _on_viewer_closed(self):
        if self.coordinator:
            self.coordinator.shutdown()  # Let coordinator handle cleanup
        self.coordinator = None
```

```python
class MasterCoordinator:
    def shutdown(self):
        """Coordinator owns cleanup of its resources."""
        if self.galvo:
            self.galvo.close()
            self.galvo = None
```

**Benefits:**
- ✓ Single source of truth
- ✓ Coordinator manages its own resources
- ✓ Can't forget to clear references
- ✓ Easier to reason about

#### Option 2: Application Context Manager
```python
class GalvoContext:
    """Context manager that ensures galvo lifecycle."""
    def __init__(self, hardware_detected, device=None):
        self.hardware_detected = hardware_detected
        self.device = device
        self.galvo = None
        self.coordinator = None

    def __enter__(self):
        if self.hardware_detected:
            self.galvo = GalvoController(device=self.device)
        else:
            self.galvo = GalvoControllerSimulated()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.coordinator:
            self.coordinator.shutdown()
        if self.galvo:
            self.galvo.close()
        # Guaranteed cleanup via context manager

# Usage:
with GalvoContext(hardware_detected, device) as ctx:
    ctx.coordinator = MasterCoordinator(galvo=ctx.galvo)
    # ... do work ...
# Automatic cleanup guaranteed
```

**Benefits:**
- ✓ Python context manager guarantees cleanup
- ✓ Single ownership model
- ✓ Exception-safe
- ✓ Clear lifecycle boundaries

---

## Recommended Actions

### Immediate (Current Fix)
- ✅ Initialize variables before try block
- ✅ Use proper None checks
- ✅ Log exceptions instead of silent swallowing

### Short-term Improvement
1. **Add defensive checks in GalvoController.close()**
   ```python
   def close(self):
       if GalvoController._instance is None:
           print("[GalvoController] Warning: close() called but singleton already released")
           return
       # ... existing cleanup ...
   ```

2. **Add cleanup verification**
   ```python
   galvo.close()
   if GalvoController._instance is not None:
       raise RuntimeError("Singleton cleanup failed!")
   ```

### Long-term Refactor
1. **Make coordinators own their resources** (Option 1)
2. **Implement context managers** for lifecycle management (Option 2)
3. **Remove duplicate galvo references** from application classes
4. **Add integration tests** for calibration → detection workflow

---

## Current Status

✅ **Fixed in latest commit**: Variables initialized, proper None checks, exceptions logged
⚠️ **Architectural risk remains**: Multiple references still exist
📝 **Recommendation**: Consider refactor to single-ownership model

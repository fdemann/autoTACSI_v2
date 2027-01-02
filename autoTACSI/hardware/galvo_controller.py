"""
GalvoController - Hardware interface with STRICT SAFETY ENFORCEMENT.

CRITICAL SAFETY FEATURES:
- SINGLETON: Only one instance allowed (prevents DAQ conflicts)
- Shutdown handlers: outputs zeroed on Ctrl+C, termination, console close and exit
- Latching emergency stop: no thread can turn the laser on again afterwards
- Maximum pulse duration
- Raises exceptions if voltage limits exceeded (doesn't silently clamp)
- Emergency stop on any violation
- Voltage history logging
- Multiple safety check layers

NOT covered (software cannot do this): a killed process, a hard crash or power
loss. The DAQ may hold its last voltage. Use a hardware interlock.

Hardware limits (DO NOT EXCEED):
- Galvo X/Y: ±0.8V (exceeding damages mirrors!)
- Laser: 0-5.0V (exceeding damages optics!)
"""
import atexit
import math
import signal
import sys
import threading

import nidaqmx
from typing import Tuple, Optional, List
from datetime import datetime
from pathlib import Path


class VoltageViolationError(Exception):
    """Raised when requested voltage exceeds safe limits."""
    pass


class GalvoController:
    """
    Interface to galvo/laser hardware with strict safety enforcement.

    SINGLETON: Only one instance allowed at a time to prevent DAQ conflicts
    and ensure clear hardware ownership.
    """

    # SINGLETON INSTANCE
    _instance = None

    # HARDWARE SAFETY LIMITS - DO NOT MODIFY
    GALVO_ABS_MAX = 0.8   # ±0.8V absolute maximum for galvos
    LASER_ABS_MAX = 5.0   # 5.0V absolute maximum for laser
    MAX_PULSE_MS = 1000   # Longest single laser pulse in milliseconds

    def __new__(cls, *args, **kwargs):
        """
        Singleton pattern: Only allow one instance at a time.

        This prevents:
        - DAQ task conflicts (can't create multiple tasks on same channels)
        - Signal handler conflicts
        - Ambiguity about which instance controls hardware

        Raises:
            RuntimeError: If instance already exists

        Note: The singleton is stored on the base GalvoController class,
        not on subclasses, to ensure proper cleanup works with inheritance.
        """
        # Always check and store on the BASE class to avoid inheritance issues
        if GalvoController._instance is not None:
            raise RuntimeError(
                "GalvoController instance already exists! "
                "Only one instance allowed to prevent hardware conflicts. "
                "Call close() on the existing instance before creating a new one.\n"
                "Tip: Use 'with GalvoController(...) as galvo:' for automatic cleanup."
            )
        instance = super().__new__(cls)
        # Store on base class, not subclass, to ensure cleanup works properly
        GalvoController._instance = instance
        return instance

    @classmethod
    def release_singleton(cls):
        """
        Forcefully release the singleton instance.

        Use this with caution - only call this if you're certain the existing
        instance has been properly closed and you need to create a new one.

        This is a safety valve for situations where the normal cleanup process
        may have left a stale reference.

        Note: Always operates on the base class to work correctly with inheritance.
        """
        if GalvoController._instance is not None:
            print("[GalvoController] Warning: Forcefully releasing singleton instance")
        GalvoController._instance = None

    def __init__(self, device="Dev1", x_channel=24, y_channel=25, laser_channel=8,
                 galvo_range=0.8, laser_max=5.0, default_power=0.1,
                 strict_mode=True, log_violations=True, violation_log_path="voltage_violations.log"):
        """
        Initialize galvo controller with strict safety checks.
        
        Args:
            device: NI-DAQ device name (default: "Dev1")
            x_channel: Analog output channel for X galvo (default: 24)
            y_channel: Analog output channel for Y galvo (default: 25)
            laser_channel: Analog output channel for laser (default: 8)
            galvo_range: Max voltage for galvos (default: 0.8V)
            laser_max: Max laser voltage (default: 5.0V)
            default_power: Default laser power in volts (default: 0.1V)
            strict_mode: If True, raise exception on voltage violation (default: True)
            log_violations: If True, log all voltage violations (default: True)
            violation_log_path: Path to violation log file
        """
        # Validate limits don't exceed hardware maximums
        if galvo_range > self.GALVO_ABS_MAX:
            raise ValueError(f"galvo_range {galvo_range}V exceeds absolute maximum {self.GALVO_ABS_MAX}V!")
        if laser_max > self.LASER_ABS_MAX:
            raise ValueError(f"laser_max {laser_max}V exceeds absolute maximum {self.LASER_ABS_MAX}V!")
        
        self.device = device
        self.x_channel = x_channel
        self.y_channel = y_channel
        self.laser_channel = laser_channel
        self.galvo_range = galvo_range
        self.laser_max = laser_max
        self.default_power = default_power
        self.strict_mode = strict_mode
        self.log_violations = log_violations
        self.violation_log_path = Path(violation_log_path)
        
        # Tasks
        self._galvo_task = None
        self._laser_task = None
        
        # State
        self._current_position = (0.0, 0.0)
        self._laser_on = False
        self._is_emergency_stopped = False
        self._is_closed = False  # Track if close() has been called

        # Voltage history for debugging
        self._voltage_history: List[dict] = []
        self._max_history_size = 1000

        # Serializes DAQ writes between the GUI, stimulation and calibration
        # threads. Reentrant because a signal handler can interrupt its holder.
        self._io_lock = threading.RLock()
        self._halt = threading.Event()  # Ends a pulse in progress

        # Signal handling for emergency shutdown
        self._original_handlers = {}
        self._console_handler = None

        # Initialize hardware
        self._initialize()

        # Install signal handlers AFTER hardware is initialized
        # This ensures cleanup handlers are ready as soon as hardware is active
        self._install_signal_handlers()
    
    def _initialize(self):
        """Create and configure DAQ tasks."""
        try:
            # Laser first: zero it before the galvos move, in case a previous
            # crash left it on
            self._laser_task = nidaqmx.Task()
            self._laser_task.ao_channels.add_ao_voltage_chan(
                f"{self.device}/ao{self.laser_channel}",
                min_val=0.0,
                max_val=self.laser_max
            )
            self.laser_off()

            # Create galvo task
            self._galvo_task = nidaqmx.Task()
            self._galvo_task.ao_channels.add_ao_voltage_chan(
                f"{self.device}/ao{self.x_channel}",
                min_val=-self.galvo_range,
                max_val=self.galvo_range
            )
            self._galvo_task.ao_channels.add_ao_voltage_chan(
                f"{self.device}/ao{self.y_channel}",
                min_val=-self.galvo_range,
                max_val=self.galvo_range
            )
            self.move_to(0.0, 0.0)

            print(f"GalvoController initialized: {self.device}")
            print(f"  Galvo X: ao{self.x_channel} (±{self.galvo_range}V)")
            print(f"  Galvo Y: ao{self.y_channel} (±{self.galvo_range}V)")
            print(f"  Laser: ao{self.laser_channel} (0-{self.laser_max}V)")
            print(f"  Safety mode: {'STRICT' if self.strict_mode else 'WARNING ONLY'}")
            print(f"  Violation logging: {'ENABLED' if self.log_violations else 'DISABLED'}")
        
        except Exception as e:
            self.close()
            raise RuntimeError(f"Failed to initialize GalvoController: {e}")
    
    def _check_galvo_voltage(self, x: float, y: float, operation: str) -> Tuple[float, float]:
        """
        Check if galvo voltages are within safe limits.
        
        Args:
            x: X voltage
            y: Y voltage
            operation: Description of operation (for error message)
        
        Returns:
            Validated (x, y) tuple
            
        Raises:
            VoltageViolationError: If voltages exceed limits and strict_mode=True
        """
        violation = False
        violation_msg = []
        
        # Check X voltage
        if not abs(x) <= self.galvo_range:  # also catches NaN
            violation = True
            violation_msg.append(f"X={x:.4f}V (limit: ±{self.galvo_range}V)")
        
        # Check Y voltage
        if not abs(y) <= self.galvo_range:
            violation = True
            violation_msg.append(f"Y={y:.4f}V (limit: ±{self.galvo_range}V)")
        
        if violation:
            error_msg = (
                f"VOLTAGE VIOLATION in {operation}!\n"
                f"  Requested: {', '.join(violation_msg)}\n"
                f"  This could DAMAGE the galvo mirrors!"
            )
            
            # Log violation
            self._log_violation("GALVO", operation, x, y, None)
            
            if self.strict_mode:
                # STRICT MODE: Stop everything and raise exception
                self._emergency_stop_on_violation(error_msg)
                raise VoltageViolationError(error_msg)
            else:
                # WARNING MODE: Clamp and continue
                print(f"WARNING: {error_msg}")
                print(f"  Clamping to safe range...")
                x = max(-self.galvo_range, min(self.galvo_range, x))
                y = max(-self.galvo_range, min(self.galvo_range, y))
        
        return x, y
    
    def _check_laser_voltage(self, power: float, operation: str) -> float:
        """
        Check if laser voltage is within safe limits.
        
        Args:
            power: Laser power in volts
            operation: Description of operation (for error message)
        
        Returns:
            Validated power
            
        Raises:
            VoltageViolationError: If power exceeds limits and strict_mode=True
        """
        if not 0 <= power <= self.laser_max:  # also catches NaN
            error_msg = (
                f"VOLTAGE VIOLATION in {operation}!\n"
                f"  Requested laser power: {power:.4f}V (limit: 0-{self.laser_max}V)\n"
                f"  This could DAMAGE the laser optics!"
            )
            
            # Log violation
            self._log_violation("LASER", operation, None, None, power)
            
            if self.strict_mode:
                # STRICT MODE: Stop everything and raise exception
                self._emergency_stop_on_violation(error_msg)
                raise VoltageViolationError(error_msg)
            else:
                # WARNING MODE: Clamp and continue
                print(f"WARNING: {error_msg}")
                print(f"  Clamping to safe range...")
                power = max(0.0, min(self.laser_max, power))
        
        return power
    
    def _log_violation(self, device: str, operation: str, x: Optional[float], 
                      y: Optional[float], laser: Optional[float]):
        """Log voltage violation to file."""
        if not self.log_violations:
            return
        
        try:
            timestamp = datetime.now().isoformat()
            log_entry = (
                f"[{timestamp}] VIOLATION - {device} - {operation} - "
                f"X={x}V Y={y}V Laser={laser}V\n"
            )
            
            with open(self.violation_log_path, 'a') as f:
                f.write(log_entry)
        
        except Exception as e:
            print(f"Warning: Could not log violation: {e}")
    
    def _emergency_stop_on_violation(self, error_msg: str):
        """Execute emergency stop due to voltage violation."""
        print("\n" + "!" * 60)
        print("!!! EMERGENCY STOP - VOLTAGE VIOLATION !!!")
        print("!" * 60)
        print(error_msg)
        print("!" * 60)
        self.emergency_stop()

    # ---- Hardware access: the ONLY places that touch the DAQ outputs ----

    def _write_galvo(self, x: float, y: float):
        self._galvo_task.write([x, y])

    def _write_laser(self, volts: float):
        self._laser_task.write(volts)

    def _require_ready(self):
        """Refuse to drive outputs once stopped or closed (call with lock held)."""
        if self._is_emergency_stopped:
            raise RuntimeError("Controller is emergency stopped!")
        if self._is_closed:
            raise RuntimeError("Controller is closed!")

    def _zero_outputs(self) -> bool:
        """
        Laser to 0V, then galvos to center. Never raises.

        The two are independent: a laser failure does not skip the galvos.

        Returns:
            True only if every open output accepted the write.
        """
        ok = True
        with self._io_lock:
            if self._laser_task is not None:
                for attempt in range(3):
                    try:
                        self._write_laser(0.0)
                        self._laser_on = False
                        break
                    except Exception as e:
                        print(f"Error turning laser off (attempt {attempt + 1}/3): {e}")
                else:
                    ok = False
                    print("!" * 70)
                    print("!!! LASER MAY STILL BE ON - SWITCH IT OFF AT THE LASER ITSELF !!!")
                    print("!" * 70)

            if self._galvo_task is not None:
                try:
                    self._write_galvo(0.0, 0.0)
                    self._current_position = (0.0, 0.0)
                except Exception as e:
                    ok = False
                    print(f"Error centering galvos: {e}")
        return ok

    def emergency_stop(self) -> bool:
        """
        Laser off, galvos centered, and refuse all further output.

        Ends any pulse in progress. Callable from any thread. Stays in effect
        until reset_emergency_stop() is called.

        Returns:
            True if the hardware accepted the shutdown.
        """
        # Set before taking the lock, so no other thread can turn the laser
        # back on after the outputs are zeroed.
        self._is_emergency_stopped = True
        self._halt.set()
        ok = self._zero_outputs()
        if ok:
            print("Emergency stop executed: laser off, galvos centered")
        return ok

    def _record_voltage(self, x: float, y: float, laser: float, operation: str):
        """Record voltage in history for debugging."""
        self._voltage_history.append({
            'timestamp': datetime.now().isoformat(),
            'x': x,
            'y': y,
            'laser': laser,
            'operation': operation
        })
        
        # Limit history size
        if len(self._voltage_history) > self._max_history_size:
            self._voltage_history.pop(0)

    def _signal_handler(self, signum, frame):
        """Emergency hardware shutdown on a termination signal, then exit."""
        print(f"\n!!! Signal {signal.Signals(signum).name} received - emergency hardware shutdown !!!")
        ok = self.emergency_stop()
        sys.exit(0 if ok else 1)

    def _install_signal_handlers(self):
        """
        Install handlers for every way the OS lets us react to termination.

        Called automatically during __init__() after hardware is initialized.
        Signals that do not exist on this platform are skipped (Windows has no
        SIGHUP). Nothing can react to SIGKILL / Task Manager "End task" /
        power loss: that needs a hardware interlock.
        """
        for name in ('SIGINT', 'SIGTERM', 'SIGHUP', 'SIGBREAK'):
            signum = getattr(signal, name, None)
            if signum is None:
                continue
            try:
                self._original_handlers[signum] = signal.signal(signum, self._signal_handler)
            except Exception as e:
                print(f"[GalvoController] Warning: Could not install {name} handler: {e}")

        # Normal interpreter exit, including sys.exit() and uncaught exceptions
        atexit.register(self.close)

        if sys.platform == 'win32':
            self._install_windows_console_handler()

        installed = ', '.join(signal.Signals(s).name for s in self._original_handlers)
        print(f"[GalvoController] Shutdown handlers active: {installed or 'NONE'}")

    def _install_windows_console_handler(self):
        """Closing the console window on Windows raises no usable Python signal."""
        try:
            import ctypes
            from ctypes import wintypes

            CTRL_CLOSE, CTRL_LOGOFF, CTRL_SHUTDOWN = 2, 5, 6

            def on_console_event(event):
                if event in (CTRL_CLOSE, CTRL_LOGOFF, CTRL_SHUTDOWN):
                    self.emergency_stop()
                return False  # let Windows continue with the default action

            handler_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
            handler = handler_type(on_console_event)
            if not ctypes.windll.kernel32.SetConsoleCtrlHandler(handler, True):
                raise ctypes.WinError()
            self._console_handler = handler  # keep alive while registered
        except Exception as e:
            print(f"[GalvoController] Warning: Could not install console-close handler: {e}")

    def _uninstall_signal_handlers(self):
        """Restore the handlers that were active before this controller."""
        atexit.unregister(self.close)
        for signum, original in self._original_handlers.items():
            try:
                if original is not None:
                    signal.signal(signum, original)
            except Exception as e:
                print(f"[GalvoController] Warning: Could not restore signal handler: {e}")
        self._original_handlers = {}

        if self._console_handler is not None:
            import ctypes
            ctypes.windll.kernel32.SetConsoleCtrlHandler(self._console_handler, False)
            self._console_handler = None

    def move_to(self, x: float, y: float):
        """
        Move galvo to position (doesn't stimulate).
        
        Args:
            x: X voltage (-galvo_range to +galvo_range)
            y: Y voltage (-galvo_range to +galvo_range)
            
        Raises:
            VoltageViolationError: If voltages exceed safe limits (strict mode)
        """
        with self._io_lock:
            self._require_ready()
            x, y = self._check_galvo_voltage(x, y, "move_to")
            self._record_voltage(x, y, 0.0, "move_to")
            self._write_galvo(x, y)
            self._current_position = (x, y)
    
    def laser_on(self, power: Optional[float] = None):
        """
        Turn laser on at specified power.
        
        Args:
            power: Laser power in volts (default: use default_power)
            
        Raises:
            VoltageViolationError: If power exceeds safe limits (strict mode)
        """
        if power is None:
            power = self.default_power

        with self._io_lock:
            self._require_ready()
            power = self._check_laser_voltage(power, "laser_on")
            x, y = self._current_position
            self._record_voltage(x, y, power, "laser_on")
            self._laser_on = True  # before the write: assume on if it fails
            self._write_laser(power)
    
    def laser_off(self):
        """
        Turn laser off. If the write fails, emergency stop (which retries) and raise.
        """
        with self._io_lock:
            if self._laser_task is None:
                return  # closed: close() already turned it off
            x, y = self._current_position
            self._record_voltage(x, y, 0.0, "laser_off")
            try:
                self._write_laser(0.0)
                self._laser_on = False
            except Exception:
                self.emergency_stop()
                raise

    def _fire(self, duration: float, power: Optional[float]):
        """One laser pulse at the current position; the laser is always turned off."""
        try:
            self.laser_on(power)
            self._halt.wait(duration / 1000.0)  # returns early on emergency stop
        finally:
            self.laser_off()

    def _check_duration(self, duration: float):
        if not (math.isfinite(duration) and 0 < duration <= self.MAX_PULSE_MS):
            raise ValueError(f"Pulse duration {duration}ms outside 0-{self.MAX_PULSE_MS}ms")
    
    def stimulate(self, position: Tuple[float, float], duration: float = 100, 
                  power: Optional[float] = None):
        """
        Stimulate at position for specified duration.
        This is the main method called by MasterCoordinator.
        
        Args:
            position: (x, y) voltage tuple
            duration: Stimulation duration in milliseconds (default: 100)
            power: Laser power in volts (default: use default_power)
            
        Raises:
            VoltageViolationError: If voltages exceed safe limits (strict mode)
        """
        self._check_duration(duration)
        x, y = position
        
        # Move to position (includes safety check)
        self.move_to(x, y)
        
        # Small delay to let galvos settle
        self._halt.wait(0.001)

        self._fire(duration, power)
    
    def pulse(self, duration: float = 100, power: Optional[float] = None):
        """
        Pulse laser at current position without moving.
        
        Args:
            duration: Pulse duration in milliseconds
            power: Laser power in volts (default: use default_power)
            
        Raises:
            VoltageViolationError: If power exceeds safe limits (strict mode)
        """
        self._check_duration(duration)
        self._fire(duration, power)

    #continous laser stim / turn laser on and leave on - mostly used for callibration
    def start_continuous(self, voltage_x, voltage_y, laser_power):
        """
        Turn on laser continuously at specified position.
        Used primarily for calibration. Leaves laser on until stop_continuous() is called.

        Args:
            voltage_x: X galvo voltage (-galvo_range to +galvo_range)
            voltage_y: Y galvo voltage (-galvo_range to +galvo_range)
            laser_power: Laser power normalized (0.0-1.0), scaled to 0-laser_max volts

        Raises:
            VoltageViolationError: If voltages exceed safe limits (strict mode)
        """
        # Scale laser power from 0-1 to 0-laser_max volts
        power_volts = laser_power * self.laser_max

        with self._io_lock:
            # Validate the power before anything moves
            power_volts = self._check_laser_voltage(power_volts, "start_continuous")
            self.move_to(voltage_x, voltage_y)
            self.laser_on(power_volts)

        print(f"Continuous stimulation started: position=({voltage_x:.3f}V, {voltage_y:.3f}V), "
              f"laser={power_volts:.3f}V ({laser_power:.1%})")

    def stop_continuous(self):
        """
        Stop continuous stimulation - turn off laser and return galvos to center.

        Raises:
            RuntimeError: If the hardware did not accept the shutdown
        """
        self._record_voltage(0.0, 0.0, 0.0, "stop_continuous")
        if not self.safety_stop():
            self.emergency_stop()
            raise RuntimeError("Could not confirm laser off / galvos centered!")

    def safety_stop(self) -> bool:
        """
        Turn laser off and return to center, without blocking further use.

        Use emergency_stop() when nothing may turn the laser on again.

        Returns:
            True if the hardware accepted the shutdown (failures are printed).
        """
        ok = self._zero_outputs()
        if ok:
            print("Safety stop: galvos centered, laser off")
        return ok

    def reset_emergency_stop(self):
        """Reset emergency stop state (use with caution!)."""
        print("Resetting emergency stop state...")
        if not self.safety_stop():
            raise RuntimeError("Hardware did not accept a safe state; staying stopped.")
        self._halt.clear()
        self._is_emergency_stopped = False
        print("Emergency stop reset. Controller ready.")
    
    def get_position(self) -> Tuple[float, float]:
        """Get current galvo position."""
        return self._current_position
    
    def is_laser_on(self) -> bool:
        """Check if laser is currently on."""
        return self._laser_on
    
    def is_emergency_stopped(self) -> bool:
        """Check if controller is in emergency stop state."""
        return self._is_emergency_stopped
    
    def get_voltage_history(self, n: int = 10) -> List[dict]:
        """Get last n voltage commands for debugging."""
        return self._voltage_history[-n:]
    
    def print_voltage_history(self, n: int = 10):
        """Print last n voltage commands."""
        print(f"\nLast {n} voltage commands:")
        for entry in self._voltage_history[-n:]:
            print(f"  [{entry['timestamp']}] {entry['operation']}: "
                  f"X={entry['x']:.3f}V Y={entry['y']:.3f}V Laser={entry['laser']:.3f}V")
    
    def close(self):
        """
        Clean up resources and release singleton instance.

        This method:
        1. Turns off laser and centers galvos
        2. Closes DAQ tasks
        3. Uninstalls signal handlers
        4. Releases singleton so a new instance can be created

        Note: This method is idempotent - safe to call multiple times.
        """
        with self._io_lock:
            if self._is_closed:
                return

            # Block further output first, then make safe, then release
            self._is_closed = True
            self._halt.set()
            self.safety_stop()
            self._close_tasks()

        self._uninstall_signal_handlers()

        # Release singleton instance
        GalvoController._instance = None

        print("GalvoController closed (singleton released)")

    def _close_tasks(self):
        """Release the DAQ tasks."""
        for name in ('_laser_task', '_galvo_task'):
            task = getattr(self, name)
            setattr(self, name, None)
            if task is not None:
                try:
                    task.close()
                except Exception as e:
                    print(f"Warning closing {name}: {e}")

    def __enter__(self):
        """Context manager support."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager cleanup."""
        self.close()
    
    def __del__(self):
        """Destructor - ensure cleanup."""
        try:
            self.close()
        except:
            pass


class GalvoControllerSimulated(GalvoController):
    """
    Simulated galvo controller for testing without hardware.

    Only the DAQ access is replaced, so simulation runs the same safety code
    as the real controller.
    """

    def _initialize(self):
        """No DAQ tasks; placeholders mark the outputs as open."""
        self._laser_task = self._galvo_task = object()
        self.laser_off()
        self.move_to(0.0, 0.0)
        print("GalvoController (SIMULATED) initialized")

    def _write_galvo(self, x: float, y: float):
        print(f"  [SIM] Galvo ({x:.3f}V, {y:.3f}V)")

    def _write_laser(self, volts: float):
        print(f"  [SIM] Laser {volts:.3f}V")

    def _close_tasks(self):
        self._laser_task = self._galvo_task = None

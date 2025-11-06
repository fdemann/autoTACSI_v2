"""
GalvoController - Hardware interface with STRICT SAFETY ENFORCEMENT.

CRITICAL SAFETY FEATURES:
- SINGLETON: Only one instance allowed (prevents DAQ conflicts)
- Signal handlers: Emergency shutdown if terminal closes (SIGHUP, SIGTERM, SIGINT)
- Raises exceptions if voltage limits exceeded (doesn't silently clamp)
- Emergency stop on any violation
- Voltage history logging
- Multiple safety check layers

Hardware limits (DO NOT EXCEED):
- Galvo X/Y: ±0.8V (exceeding damages mirrors!)
- Laser: 0-5.0V (exceeding damages optics!)
"""
import nidaqmx
import time
import signal
import sys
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

        # Signal handling for emergency shutdown
        self._original_sigint = None
        self._original_sigterm = None
        self._original_sighup = None
        self._signal_handlers_installed = False

        # Initialize hardware
        self._initialize()

        # Install signal handlers AFTER hardware is initialized
        # This ensures cleanup handlers are ready as soon as hardware is active
        self._install_signal_handlers()
    
    def _initialize(self):
        """Create and configure DAQ tasks."""
        try:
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
            
            # Create laser task
            self._laser_task = nidaqmx.Task()
            self._laser_task.ao_channels.add_ao_voltage_chan(
                f"{self.device}/ao{self.laser_channel}",
                min_val=0.0,
                max_val=self.laser_max
            )
            
            # Move to safe position
            self.move_to(0.0, 0.0)
            self.laser_off()
            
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
        if abs(x) > self.galvo_range:
            violation = True
            violation_msg.append(f"X={x:.4f}V (limit: ±{self.galvo_range}V)")
        
        # Check Y voltage
        if abs(y) > self.galvo_range:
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
        if power < 0 or power > self.laser_max:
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
        
        self._is_emergency_stopped = True
        
        try:
            # Turn off laser immediately
            if self._laser_task:
                self._laser_task.write(0.0)
            
            # Return galvos to center
            if self._galvo_task:
                self._galvo_task.write([0.0, 0.0])
            
            print("Emergency stop executed: laser off, galvos centered")
        except Exception as e:
            print(f"Error during emergency stop: {e}")
    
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
        """
        CRITICAL: Emergency hardware shutdown when process receives termination signal.

        This handles terminal close (SIGHUP), kill commands (SIGTERM), and Ctrl+C (SIGINT).
        It's essential for preventing the laser from staying on if the program terminates
        unexpectedly.

        Three-level safety fallback:
        1. Try safety_stop() - standard emergency shutdown
        2. Try direct laser off + galvo center
        3. Exit process

        Args:
            signum: Signal number
            frame: Current stack frame (unused)
        """
        signal_name = signal.Signals(signum).name
        print(f"\n\n{'!'*70}")
        print(f"!!! CRITICAL: Signal {signal_name} received !!!")
        print(f"!!! Executing emergency hardware shutdown !!!")
        print(f"{'!'*70}\n")

        try:
            # First attempt: Use safety_stop (turns off laser, centers galvos)
            self.safety_stop()
            print("✓ Emergency shutdown completed via safety_stop()")
        except Exception as e:
            print(f"✗ safety_stop() failed: {e}")
            print("Attempting direct hardware shutdown...")

            # Second attempt: Direct DAQ writes
            try:
                if self._laser_task:
                    self._laser_task.write(0.0)
                    print("✓ Laser turned OFF (direct write)")

                if self._galvo_task:
                    self._galvo_task.write([0.0, 0.0])
                    print("✓ Galvos centered (direct write)")

                print("✓ Emergency hardware reset completed")
            except Exception as e2:
                print(f"✗ CRITICAL: Direct hardware shutdown failed: {e2}")
                print("!!! WARNING: Hardware may not be in safe state !!!")

        print("\nExiting due to signal...")
        print("="*70)
        sys.exit(0)

    def _install_signal_handlers(self):
        """
        Install signal handlers for emergency shutdown.

        Called automatically during __init__() after hardware is initialized.
        Saves original handlers so they can be restored on close().
        """
        if self._signal_handlers_installed:
            return

        try:
            print("[GalvoController] Installing emergency shutdown signal handlers...")
            self._original_sigint = signal.signal(signal.SIGINT, self._signal_handler)
            self._original_sigterm = signal.signal(signal.SIGTERM, self._signal_handler)
            self._original_sighup = signal.signal(signal.SIGHUP, self._signal_handler)
            self._signal_handlers_installed = True
            print("[GalvoController] ✓ Signal handlers active (SIGINT, SIGTERM, SIGHUP)")
        except Exception as e:
            print(f"[GalvoController] ⚠ Warning: Could not install signal handlers: {e}")

    def _uninstall_signal_handlers(self):
        """
        Restore original signal handlers.

        Called automatically during close() to return signal handling to
        the state before GalvoController was created.
        """
        if not self._signal_handlers_installed:
            return

        try:
            if self._original_sigint is not None:
                signal.signal(signal.SIGINT, self._original_sigint)
            if self._original_sigterm is not None:
                signal.signal(signal.SIGTERM, self._original_sigterm)
            if self._original_sighup is not None:
                signal.signal(signal.SIGHUP, self._original_sighup)
            self._signal_handlers_installed = False
            print("[GalvoController] Signal handlers restored")
        except Exception as e:
            print(f"[GalvoController] ⚠ Warning: Could not restore signal handlers: {e}")

    def move_to(self, x: float, y: float):
        """
        Move galvo to position (doesn't stimulate).
        
        Args:
            x: X voltage (-galvo_range to +galvo_range)
            y: Y voltage (-galvo_range to +galvo_range)
            
        Raises:
            VoltageViolationError: If voltages exceed safe limits (strict mode)
        """
        if self._is_emergency_stopped:
            raise RuntimeError("Controller is emergency stopped! Cannot move galvos.")
        
        # SAFETY CHECK
        x, y = self._check_galvo_voltage(x, y, "move_to")
        
        # Record voltage
        self._record_voltage(x, y, 0.0, "move_to")
        
        # Write to galvos
        self._galvo_task.write([x, y])
        self._current_position = (x, y)
    
    def laser_on(self, power: Optional[float] = None):
        """
        Turn laser on at specified power.
        
        Args:
            power: Laser power in volts (default: use default_power)
            
        Raises:
            VoltageViolationError: If power exceeds safe limits (strict mode)
        """
        if self._is_emergency_stopped:
            raise RuntimeError("Controller is emergency stopped! Cannot turn laser on.")
        
        if power is None:
            power = self.default_power
        
        # SAFETY CHECK
        power = self._check_laser_voltage(power, "laser_on")
        
        # Record voltage
        x, y = self._current_position
        self._record_voltage(x, y, power, "laser_on")
        
        # Write to laser
        self._laser_task.write(power)
        self._laser_on = True
    
    def laser_off(self):
        """Turn laser off."""
        # Record voltage
        x, y = self._current_position
        self._record_voltage(x, y, 0.0, "laser_off")
        
        self._laser_task.write(0.0)
        self._laser_on = False
    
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
        if self._is_emergency_stopped:
            raise RuntimeError("Controller is emergency stopped! Cannot stimulate.")
        
        x, y = position
        
        # Move to position (includes safety check)
        self.move_to(x, y)
        
        # Small delay to let galvos settle
        time.sleep(0.001)
        
        # Turn laser on (includes safety check)
        self.laser_on(power)
        
        # Wait for duration
        time.sleep(duration / 1000.0)
        
        # Turn laser off
        self.laser_off()
    
    def pulse(self, duration: float = 100, power: Optional[float] = None):
        """
        Pulse laser at current position without moving.
        
        Args:
            duration: Pulse duration in milliseconds
            power: Laser power in volts (default: use default_power)
            
        Raises:
            VoltageViolationError: If power exceeds safe limits (strict mode)
        """
        if self._is_emergency_stopped:
            raise RuntimeError("Controller is emergency stopped! Cannot pulse.")
        
        self.laser_on(power)
        time.sleep(duration / 1000.0)
        self.laser_off()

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
        if self._is_emergency_stopped:
            raise RuntimeError("Controller is emergency stopped! Cannot start continuous.")

        # Scale laser power from 0-1 to 0-laser_max volts
        power_volts = laser_power * self.laser_max

        # SAFETY CHECK - validate galvo voltages
        voltage_x, voltage_y = self._check_galvo_voltage(voltage_x, voltage_y, "start_continuous")

        # SAFETY CHECK - validate laser power
        power_volts = self._check_laser_voltage(power_volts, "start_continuous")

        # Record voltage
        self._record_voltage(voltage_x, voltage_y, power_volts, "start_continuous")

        # Move galvos to position
        self._galvo_task.write([voltage_x, voltage_y])
        self._current_position = (voltage_x, voltage_y)

        # Turn laser on at specified power
        self._laser_task.write(power_volts)
        self._laser_on = True

        print(f"Continuous stimulation started: position=({voltage_x:.3f}V, {voltage_y:.3f}V), "
              f"laser={power_volts:.3f}V ({laser_power:.1%})")

    def stop_continuous(self):
        """
        Stop continuous stimulation - turn off laser and return galvos to center.
        This is essentially the same as safety_stop() but with explicit naming
        for calibration workflows.
        """
        # Record voltage
        self._record_voltage(0.0, 0.0, 0.0, "stop_continuous")

        # Turn off laser
        self._laser_task.write(0.0)
        self._laser_on = False

        # Return galvos to center
        self._galvo_task.write([0.0, 0.0])
        self._current_position = (0.0, 0.0)

        print("Continuous stimulation stopped: laser off, galvos centered")
    
    def safety_stop(self):
        """
        Emergency stop - return to center and turn laser off.

        This method always attempts to make the hardware safe, regardless of
        close() state. If tasks are already closed, the writes will fail but
        the exception is caught and reported.
        """
        try:
            # Turn off laser if task exists
            if self._laser_task:
                self._laser_task.write(0.0)
                self._laser_on = False

            # Center galvos if task exists
            if self._galvo_task:
                self._galvo_task.write([0.0, 0.0])
                self._current_position = (0.0, 0.0)

            print("Safety stop: galvos centered, laser off")
        except Exception as e:
            print(f"Warning during safety stop: {e}")
    
    def reset_emergency_stop(self):
        """Reset emergency stop state (use with caution!)."""
        print("Resetting emergency stop state...")
        self._is_emergency_stopped = False
        self.safety_stop()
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
        # Already closed - nothing to do
        if self._is_closed:
            return

        self._is_closed = True

        # Safety stop BEFORE closing tasks
        try:
            self.safety_stop()
        except Exception as e:
            print(f"Warning during safety stop: {e}")

        # Close galvo task
        if self._galvo_task:
            try:
                self._galvo_task.close()
            except Exception as e:
                # Ignore if already closed
                if "already closed" not in str(e).lower():
                    print(f"Warning closing galvo task: {e}")
            finally:
                self._galvo_task = None

        # Close laser task
        if self._laser_task:
            try:
                self._laser_task.close()
            except Exception as e:
                # Ignore if already closed
                if "already closed" not in str(e).lower():
                    print(f"Warning closing laser task: {e}")
            finally:
                self._laser_task = None

        # Uninstall signal handlers
        self._uninstall_signal_handlers()

        # Release singleton instance
        GalvoController._instance = None

        print("GalvoController closed (singleton released)")
    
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


# Simulation version
class GalvoControllerSimulated(GalvoController):
    """Simulated galvo controller for testing without hardware."""
    
    def _initialize(self):
        """Mock initialization."""
        self._current_position = (0.0, 0.0)
        self._laser_on = False
        self._is_emergency_stopped = False
        self._is_closed = False  # Track if close() has been called
        print(f"GalvoController (SIMULATED) initialized")
        print(f"  Galvo X: ao{self.x_channel} (±{self.galvo_range}V)")
        print(f"  Galvo Y: ao{self.y_channel} (±{self.galvo_range}V)")
        print(f"  Laser: ao{self.laser_channel} (0-{self.laser_max}V)")
        print(f"  Safety mode: {'STRICT' if self.strict_mode else 'WARNING ONLY'}")
    
    def move_to(self, x: float, y: float):
        """Simulate galvo movement (still enforces safety checks!)."""
        if self._is_emergency_stopped:
            raise RuntimeError("Controller is emergency stopped! Cannot move galvos.")
        
        # SAFETY CHECK (even in simulation!)
        x, y = self._check_galvo_voltage(x, y, "move_to [SIM]")
        
        self._current_position = (x, y)
        self._record_voltage(x, y, 0.0, "move_to [SIM]")
        print(f"  [SIM] Move galvo to ({x:.3f}V, {y:.3f}V)")
    
    def laser_on(self, power: Optional[float] = None):
        """Simulate laser on (still enforces safety checks!)."""
        if self._is_emergency_stopped:
            raise RuntimeError("Controller is emergency stopped! Cannot turn laser on.")
        
        if power is None:
            power = self.default_power
        
        # SAFETY CHECK (even in simulation!)
        power = self._check_laser_voltage(power, "laser_on [SIM]")
        
        self._laser_on = True
        x, y = self._current_position
        self._record_voltage(x, y, power, "laser_on [SIM]")
        print(f"  [SIM] Laser ON at {power:.3f}V")
    
    def laser_off(self):
        """Simulate laser off."""
        self._laser_on = False
        x, y = self._current_position
        self._record_voltage(x, y, 0.0, "laser_off [SIM]")
        print(f"  [SIM] Laser OFF")

    def start_continuous(self, voltage_x, voltage_y, laser_power):
        """Simulate continuous stimulation (still enforces safety checks!)."""
        if self._is_emergency_stopped:
            raise RuntimeError("Controller is emergency stopped! Cannot start continuous.")

        # Scale laser power from 0-1 to 0-laser_max volts
        power_volts = laser_power * self.laser_max

        # SAFETY CHECK (even in simulation!)
        voltage_x, voltage_y = self._check_galvo_voltage(voltage_x, voltage_y, "start_continuous [SIM]")
        power_volts = self._check_laser_voltage(power_volts, "start_continuous [SIM]")

        # Update state
        self._current_position = (voltage_x, voltage_y)
        self._laser_on = True
        self._record_voltage(voltage_x, voltage_y, power_volts, "start_continuous [SIM]")

        print(f"  [SIM] Continuous stimulation started: position=({voltage_x:.3f}V, {voltage_y:.3f}V), "
              f"laser={power_volts:.3f}V ({laser_power:.1%})")

    def stop_continuous(self):
        """Simulate stopping continuous stimulation."""
        self._laser_on = False
        self._current_position = (0.0, 0.0)
        self._record_voltage(0.0, 0.0, 0.0, "stop_continuous [SIM]")
        print(f"  [SIM] Continuous stimulation stopped: laser off, galvos centered")

    def safety_stop(self):
        """
        Simulated safety stop.

        Always attempts to make hardware safe, regardless of close() state.
        """
        self._current_position = (0.0, 0.0)
        self._laser_on = False
        print("  [SIM] Safety stop: galvos centered, laser off")
    
    def close(self):
        """
        Simulated cleanup with singleton release.

        Even in simulation mode, properly releases the singleton and
        uninstalls signal handlers.

        Note: This method is idempotent - safe to call multiple times.
        """
        # Already closed - nothing to do
        if self._is_closed:
            return

        self._is_closed = True

        self.safety_stop()

        # Uninstall signal handlers
        self._uninstall_signal_handlers()

        # Release singleton instance
        GalvoController._instance = None

        print("GalvoController (SIMULATED) closed (singleton released)")
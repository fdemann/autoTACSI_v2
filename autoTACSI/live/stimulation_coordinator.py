"""
StimulationCoordinator - Manages timer-based stimulation.

Responsibilities:
- Runs independent timer loop (e.g., every 2 seconds)
- Reads current stimulation points from MasterCoordinator
- Actuates galvo/laser when enabled
- Decoupled from image detection rate
"""
import threading
import time
from typing import Callable, List, Tuple, Optional

from autoTACSI.hardware import GalvoController
from autoTACSI.core import TrackedMicrobot


class StimulationCoordinator:
    """
    Coordinates periodic stimulation independent of image acquisition rate.

    Key features:
    - Timer-based stimulation (fixed interval, e.g., 2 seconds)
    - Decoupled from detection rate
    - Multiple stimulation modes (single, sequential)
    - Per-bot enable/disable support
    """

    def __init__(
        self,
        galvo: GalvoController,
        get_bots_callback: Callable[[], List[TrackedMicrobot]],
        interval: float = 2.0,
        duration: int = 100,
        mode: str = 'single',
        power_percent: float = 2.0
    ):
        """
        Initialize stimulation coordinator.

        Args:
            galvo: GalvoController instance
            get_bots_callback: Function to call to get current tracked bots
            interval: Stimulation interval in seconds (default: 2.0)
            duration: Laser pulse duration in milliseconds (default: 100)
            mode: Stimulation mode - 'single' or 'sequential'
                  'single': Stimulate first bot only
                  'sequential': Stimulate all bots in rapid sequence
            power_percent: Laser power as percentage 0-100 (default: 2.0%)
        """
        self.galvo = galvo
        self.get_bots = get_bots_callback
        self.interval = interval
        self.duration = duration
        self.mode = mode
        self.power_percent = power_percent

        # State
        self.enabled = False
        self.timer_thread = None
        self.stop_event = threading.Event()

        # Statistics
        self.stim_count = 0
        self.last_stim_time = None

    def start(self):
        """Start periodic stimulation."""
        if self.enabled:
            print("StimulationCoordinator: Already running")
            return

        self.enabled = True
        self.stop_event.clear()
        self.stim_count = 0

        # Start timer thread
        self.timer_thread = threading.Thread(target=self._stim_loop, daemon=True)
        self.timer_thread.start()

        print(f"StimulationCoordinator: Started (interval={self.interval}s, mode={self.mode})")

    def stop(self):
        """Stop periodic stimulation."""
        if not self.enabled:
            return

        self.enabled = False
        self.stop_event.set()

        # Wait for thread to finish
        if self.timer_thread and self.timer_thread.is_alive():
            self.timer_thread.join(timeout=2.0)

        print(f"StimulationCoordinator: Stopped (delivered {self.stim_count} stimulations)")

    def _stim_loop(self):
        """Main stimulation loop (runs in separate thread)."""
        while self.enabled and not self.stop_event.is_set():
            try:
                # Get current tracked bots from master
                bots = self.get_bots()

                # Stimulate based on mode
                if self.mode == 'single':
                    self._stimulate_single(bots)
                elif self.mode == 'sequential':
                    self._stimulate_sequential(bots)
                else:
                    print(f"StimulationCoordinator: Unknown mode '{self.mode}'")

            except Exception as e:
                print(f"StimulationCoordinator: Error in stim loop: {e}")

            # Wait for next interval
            self.stop_event.wait(self.interval)

    def _stimulate_single(self, bots: List[TrackedMicrobot]):
        """
        Stimulate single bot (first in list).

        Args:
            bots: List of tracked microbots
        """
        if not bots:
            return

        # Take first bot
        bot = bots[0]

        # Check if stimulation enabled for this bot and voltage available
        if not bot.enabled_for_stimulation or bot.stimulation_voltage is None:
            return

        # Convert power percentage to volts
        power_volts = self._percent_to_volts(self.power_percent)

        # Stimulate
        try:
            self.galvo.stimulate(bot.stimulation_voltage, duration=self.duration, power=power_volts)
            self.stim_count += 1
            self.last_stim_time = time.time()
            print(f"StimulationCoordinator: Stimulated bot {bot.id} at "
                  f"({bot.stimulation_voltage[0]:.3f}V, {bot.stimulation_voltage[1]:.3f}V) "
                  f"with {self.power_percent:.1f}% power ({power_volts:.3f}V)")

        except Exception as e:
            print(f"StimulationCoordinator: Failed to stimulate bot {bot.id}: {e}")

    def _stimulate_sequential(self, bots: List[TrackedMicrobot]):
        """
        Stimulate all bots in rapid sequence.

        Args:
            bots: List of tracked microbots
        """
        if not bots:
            return

        stimulated_count = 0
        power_volts = self._percent_to_volts(self.power_percent)

        for bot in bots:
            # Check if stimulation enabled for this bot and voltage available
            if not bot.enabled_for_stimulation or bot.stimulation_voltage is None:
                continue

            try:
                # Stimulate this bot
                self.galvo.stimulate(bot.stimulation_voltage, duration=self.duration, power=power_volts)
                stimulated_count += 1
                self.stim_count += 1

                # Small delay between bots (10ms)
                time.sleep(0.01)

            except Exception as e:
                print(f"StimulationCoordinator: Failed to stimulate bot {bot.id}: {e}")

        if stimulated_count > 0:
            self.last_stim_time = time.time()
            print(f"StimulationCoordinator: Stimulated {stimulated_count} bots "
                  f"at {self.power_percent:.1f}% power ({power_volts:.3f}V)")

    def set_interval(self, interval: float):
        """
        Change stimulation interval.

        Args:
            interval: New interval in seconds
        """
        self.interval = interval
        print(f"StimulationCoordinator: Interval changed to {interval}s")

    def set_duration(self, duration: int):
        """
        Change stimulation duration.

        Args:
            duration: New duration in milliseconds
        """
        if duration < 1:
            print(f"StimulationCoordinator: Invalid duration {duration}ms (must be >= 1)")
            return

        self.duration = duration
        print(f"StimulationCoordinator: Duration changed to {duration}ms")

    def set_power_percent(self, power_percent: float):
        """
        Change laser power.

        Args:
            power_percent: New power as percentage (0-100)
        """
        if not (0 <= power_percent <= 100):
            print(f"StimulationCoordinator: Invalid power {power_percent}% (must be 0-100)")
            return

        self.power_percent = power_percent
        power_volts = self._percent_to_volts(power_percent)
        print(f"StimulationCoordinator: Power changed to {power_percent:.1f}% ({power_volts:.3f}V)")

    def set_mode(self, mode: str):
        """
        Change stimulation mode.

        Args:
            mode: 'single' or 'sequential'
        """
        if mode not in ['single', 'sequential']:
            print(f"StimulationCoordinator: Invalid mode '{mode}' (use 'single' or 'sequential')")
            return

        self.mode = mode
        print(f"StimulationCoordinator: Mode changed to {mode}")

    def _percent_to_volts(self, percent: float) -> float:
        """
        Convert power percentage to volts.

        Args:
            percent: Power as percentage (0-100)

        Returns:
            Power in volts (0.0-5.0V)
        """
        # Laser max is 5.0V (from GalvoController default)
        return (percent / 100.0) * 5.0

    def get_stats(self) -> dict:
        """Get current statistics."""
        return {
            'enabled': self.enabled,
            'interval': self.interval,
            'duration': self.duration,
            'power_percent': self.power_percent,
            'mode': self.mode,
            'stim_count': self.stim_count,
            'last_stim_time': self.last_stim_time
        }

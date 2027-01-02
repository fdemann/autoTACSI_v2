"""
Laser shutdown tests against a fake DAQ that, like a real analog output card,
holds the last voltage written to it. No hardware or NI driver needed.
"""
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
import types
from pathlib import Path

import pytest

LASER = "Dev1/ao8"


class FakeDAQ(types.ModuleType):
    def __init__(self):
        super().__init__("nidaqmx")
        self.outputs = {}
        self.failures = 0  # how many upcoming "laser off" writes fail
        daq = self

        class Task:
            def __init__(self):
                self.channels = []
                self.ao_channels = self

            def add_ao_voltage_chan(self, channel, **_):
                self.channels.append(channel)

            def write(self, values):
                values = values if isinstance(values, list) else [values]
                if self.channels == [LASER] and values == [0.0] and daq.failures:
                    daq.failures -= 1
                    raise IOError("DAQ write failed")
                daq.outputs.update(zip(self.channels, values))

            def close(self):
                pass

        self.Task = Task


daq = sys.modules["nidaqmx"] = FakeDAQ()

from autoTACSI.hardware import GalvoController, GalvoControllerSimulated  # noqa: E402
from autoTACSI.calibration.calibration_coordinator import CalibrationCoordinator  # noqa: E402
from autoTACSI.live.stimulation_coordinator import StimulationCoordinator  # noqa: E402

BOT = types.SimpleNamespace(id=1, enabled_for_stimulation=True, stimulation_voltage=(0.1, 0.1))


@pytest.fixture(params=[GalvoController, GalvoControllerSimulated])
def any_galvo(request):
    daq.failures = 0
    with request.param(log_violations=False) as g:
        yield g


@pytest.fixture
def galvo():
    daq.failures = 0
    with GalvoController(log_violations=False) as g:
        yield g


def wait_for(condition, timeout=2.0):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.001)


def test_emergency_stop_ends_pulse_and_blocks_output(any_galvo):
    thread = threading.Thread(target=any_galvo.stimulate, args=((0.1, 0.1), 1000, 0.5))
    thread.start()
    wait_for(any_galvo.is_laser_on)
    any_galvo.emergency_stop()
    thread.join(0.5)
    assert not thread.is_alive() and not any_galvo.is_laser_on()
    for action in (lambda: any_galvo.laser_on(0.1), lambda: any_galvo.pulse(10, 0.1),
                   lambda: any_galvo.start_continuous(0, 0, 0.02)):
        with pytest.raises(RuntimeError):
            action()
    any_galvo.reset_emergency_stop()
    any_galvo.pulse(1, 0.1)
    assert not any_galvo.is_laser_on()


@pytest.mark.parametrize("duration", [0, -1, 1001, float("nan"), float("inf")])
def test_bad_duration_never_fires(any_galvo, duration):
    with pytest.raises(ValueError):
        any_galvo.pulse(duration, 0.1)
    assert not any_galvo.is_laser_on()


@pytest.mark.parametrize("power", [-0.1, 5.1, float("nan")])
def test_bad_power_stops_everything(any_galvo, power):
    with pytest.raises(Exception, match="VIOLATION"):
        any_galvo.stimulate((0, 0), 10, power)
    assert any_galvo.is_emergency_stopped() and not any_galvo.is_laser_on()


def test_failed_laser_off_is_retried(galvo):
    daq.failures = 1
    with pytest.raises(IOError):
        galvo.pulse(1, 0.5)
    assert daq.outputs[LASER] == 0.0
    assert galvo.is_emergency_stopped()


def test_unconfirmed_laser_off_is_reported(galvo, capsys):
    galvo.laser_on(0.5)
    daq.failures = 3
    assert galvo.emergency_stop() is False
    assert "LASER MAY STILL BE ON" in capsys.readouterr().out


def test_works_without_sighup(monkeypatch):
    """Windows has no SIGHUP."""
    monkeypatch.delattr(signal, "SIGHUP", raising=False)
    before = signal.getsignal(signal.SIGTERM)
    with GalvoController() as g:
        assert signal.getsignal(signal.SIGTERM) == g._signal_handler
    assert signal.getsignal(signal.SIGTERM) == before


def test_no_pulse_after_stop_while_waiting_for_bots():
    daq.failures = 0
    entered, release = threading.Event(), threading.Event()

    def get_bots():
        entered.set()
        release.wait(5)
        return [BOT]

    coord = StimulationCoordinator(get_bots, hardware_config={"device": "Dev1"})
    coord.start()
    entered.wait(2)
    coord.stop_event.set()
    release.set()
    coord.timer_thread.join(2)
    assert coord.stim_count == 0
    coord.shutdown()


def test_calibration_cancel_turns_laser_off(galvo, tmp_path):
    coord = CalibrationCoordinator.__new__(CalibrationCoordinator)  # skip Qt click dialog
    coord.galvo, coord.laser_power = galvo, 0.02
    coord._image_event, coord._cancelled = threading.Event(), False
    result = []
    thread = threading.Thread(target=lambda: result.append(coord._calibrate_one_point((0.4, 0.4))))
    thread.start()
    wait_for(lambda: daq.outputs[LASER] > 0)
    coord.cancel()
    thread.join(1)
    assert result == [None] and daq.outputs[LASER] == 0.0


@pytest.mark.parametrize("ending", [
    "os.kill(os.getpid(), signal.SIGTERM); time.sleep(5)",
    "sys.exit(0)",
    "raise RuntimeError('crash')",
])
@pytest.mark.skipif(sys.platform == "win32", reason="os.kill cannot deliver SIGTERM on Windows")
def test_laser_off_after_process_ends_mid_stimulation(ending, tmp_path):
    """The DAQ holds its output, so the last value written is what the laser does."""
    record = tmp_path / "laser"
    code = f"""
        import atexit, os, signal, sys, threading, time
        sys.path.insert(0, {str(Path(__file__).parent)!r})
        from test_laser_safety import daq, GalvoController, LASER
        # Registered first so it runs last: gives a stray thread time to misfire
        atexit.register(lambda: (time.sleep(0.1), open({str(record)!r}, 'w').write(str(daq.outputs[LASER]))))
        g = GalvoController()
        def loop():
            while True:
                try: g.stimulate((0.1, 0.1), 200, 0.5)
                except RuntimeError: time.sleep(0.001)
        threading.Thread(target=loop, daemon=True).start()
        while not g.is_laser_on(): time.sleep(0.001)
        {ending}
    """
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).parents[1])}
    subprocess.run([sys.executable, "-c", textwrap.dedent(code)], env=env, timeout=30)
    assert record.read_text() == "0.0"

import subprocess
import sys
import time

from nobody.turn import turn

HOLD = "import sys, time, pathlib; from nobody.turn import turn\nwith turn(pathlib.Path(sys.argv[1])): print('in', flush=True); time.sleep(float(sys.argv[2]))"


def test_a_second_command_waits_and_a_killed_one_holds_up_nobody(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "engine")
    path = tmp_path / "lock"
    for seconds, kill in ((0.5, False), (60, True)):
        one = subprocess.Popen([sys.executable, "-c", HOLD, str(path), str(seconds)], stdout=subprocess.PIPE, text=True)
        assert one.stdout.readline() == "in\n"
        began = time.monotonic()
        if kill:
            one.kill()
        with turn(path):
            assert one.wait(5) == (-9 if kill else 0)
            assert kill or time.monotonic() - began > 0.2
        assert time.monotonic() - began < 10
    assert "waiting for another job" in capsys.readouterr().err

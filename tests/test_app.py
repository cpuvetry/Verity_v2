import os
import subprocess
import sys
import time

from verity.storage.paths import log_dir


def env_for(tmp_path):
    return {**os.environ, "LOCALAPPDATA": str(tmp_path), "APPDATA": str(tmp_path), "TMPDIR": str(tmp_path),
            "TEMP": str(tmp_path), "TMP": str(tmp_path), "QT_QPA_PLATFORM": "offscreen"}


def log_text(tmp_path):
    path = tmp_path / "Verity" / "logs" / "verity.log"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_log_dir_follows_localappdata(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert log_dir() == tmp_path / "Verity" / "logs"


def test_smoke_run(tmp_path):
    result = subprocess.run([sys.executable, "-m", "verity", "--smoke"], env=env_for(tmp_path), timeout=60)
    assert result.returncode == 0
    assert "Verity started" in log_text(tmp_path)


def test_second_launch_exits_and_first_keeps_running(tmp_path):
    env = env_for(tmp_path)
    first = subprocess.Popen([sys.executable, "-m", "verity"], env=env)
    try:
        deadline = time.time() + 30
        while "Verity started" not in log_text(tmp_path):
            assert time.time() < deadline and first.poll() is None
            time.sleep(0.1)
        second = subprocess.run([sys.executable, "-m", "verity"], env=env, timeout=60)
        assert second.returncode == 0
        assert first.poll() is None
        assert log_text(tmp_path).count("Verity started") == 1
    finally:
        first.kill()
        first.wait()

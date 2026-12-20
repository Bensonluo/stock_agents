"""The archive command gives a machine-readable failure for invalid inputs."""

import json
import subprocess
import sys
from pathlib import Path


def test_command_rejects_invalid_archive(tmp_path):
    path = tmp_path / "bad.zip"
    path.write_bytes(b"not a zip")
    command = Path(__file__).resolve().parents[3] / "scripts/rerun_walkforward_archive.py"
    result = subprocess.run(
        [sys.executable, str(command), str(path)], capture_output=True, text=True
    )
    assert result.returncode == 2
    assert "error" in json.loads(result.stdout)

import os
import subprocess
import sys
from pathlib import Path


def test_claim_eval_gate_subprocess() -> None:
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    result = subprocess.run(
        [sys.executable, "-m", "tests.run_claim_eval"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"
    assert "claim eval gate ok" in result.stdout
    assert "unsupported_total=0" in result.stdout

import os
import subprocess
import sys
from pathlib import Path


def test_admin_sources_feedback_subprocess() -> None:
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    env.setdefault(
        "DATABASE_URL",
        "postgresql+asyncpg://myjobportal:myjobportal_dev@localhost:15432/myjobportal_test",
    )
    result = subprocess.run(
        [sys.executable, "-m", "tests.run_admin_sources_feedback_check"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"
    assert "admin sources feedback check ok" in result.stdout

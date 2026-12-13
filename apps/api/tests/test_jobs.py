import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from app.modules.ingestion.base import JobSourceAdapter
from app.modules.ingestion.dto import JobDTO


class FakeAdapter(JobSourceAdapter):
    name = "fake"

    async def fetch(self, cursor: str | None = None) -> AsyncIterator[JobDTO]:
        suffix = uuid.uuid4().hex[:8]
        yield JobDTO(
            title=f"Senior Backend Engineer {suffix}",
            description=(
                f"Build APIs with Python and FastAPI. PostgreSQL experience required {suffix}."
            ),
            apply_url=f"https://example.com/apply/{suffix}",
            canonical_url=f"https://example.com/apply/{suffix}",
            company_name="Acme",
            location="Bengaluru, India",
            country="IN",
            remote_type="hybrid",
            employment_type="full_time",
            seniority="senior",
            tags=["python", "fastapi"],
            skills=["python", "fastapi", "postgresql"],
            external_id=suffix,
        )
        yield JobDTO(
            title=f"Frontend Developer {suffix}",
            description=f"React and TypeScript role, remote friendly {suffix}.",
            apply_url=f"https://example.com/apply/{suffix}-2",
            canonical_url=f"https://example.com/apply/{suffix}-2",
            company_name="Globex",
            location="Remote",
            country="US",
            remote_type="remote",
            employment_type="full_time",
            seniority="mid",
            tags=["react", "typescript"],
            skills=["react", "typescript"],
            external_id=f"{suffix}-2",
        )


def test_ingest_search_and_dedupe_subprocess() -> None:
    root = Path(__file__).resolve().parents[1]
    env = dict(**__import__("os").environ)
    env.setdefault(
        "DATABASE_URL",
        "postgresql+asyncpg://myjobportal:myjobportal_dev@localhost:15432/myjobportal_test",
    )
    result = subprocess.run(
        [sys.executable, "-m", "tests.run_jobs_check"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"
    assert "jobs check ok" in result.stdout

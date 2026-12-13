import asyncio
import sys
import uuid

from app.db.session import async_session_factory
from app.modules.ingestion.dto import JobDTO
from app.modules.ingestion.service import ingest_source, upsert_jobs
from app.modules.jobs.service import search_jobs
from tests.test_jobs import FakeAdapter


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    dto = JobDTO(
        title=f"Platform Engineer {suffix}",
        description=f"Kubernetes and AWS platform role {suffix}.",
        apply_url=f"https://example.com/platform/{suffix}",
        canonical_url=f"https://example.com/platform/{suffix}",
        company_name="Umbrella",
        location="Remote",
        country="US",
        remote_type="remote",
    )
    async with async_session_factory() as db:
        result = await ingest_source(db, "fake", adapter=FakeAdapter())
        if result["created"] < 2:
            print(f"expected >=2 created, got {result}", file=sys.stderr)
            return 1
        page = await search_jobs(db, None, q="Backend")
        if not any("Backend" in item.title for item in page.items):
            print("search did not find Backend jobs", file=sys.stderr)
            return 1
        first = await upsert_jobs(db, "fake", [dto])
        second = await upsert_jobs(db, "fake", [dto])
        if first["created"] != 1 or second["created"] != 0 or second["updated"] != 1:
            print(f"dedupe failed: first={first} second={second}", file=sys.stderr)
            return 1
    print("jobs check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime

import httpx

from app.modules.ingestion.base import JobSourceAdapter
from app.modules.ingestion.dto import JobDTO

API_URL = "https://remotive.com/api/remote-jobs"


class RemotiveAdapter(JobSourceAdapter):
    name = "remotive"

    async def fetch(self, cursor: str | None = None) -> AsyncIterator[JobDTO]:
        _ = cursor
        async with httpx.AsyncClient(
            timeout=30, headers={"User-Agent": "MyJobPortal/0.1"}
        ) as client:
            response = await client.get(API_URL, params={"limit": 100})
            response.raise_for_status()
            payload = response.json()

        jobs: list[JobDTO] = []
        raw_jobs = payload.get("jobs") if isinstance(payload, dict) else []
        if isinstance(raw_jobs, list):
            for item in raw_jobs:
                if not isinstance(item, dict):
                    continue
                apply_url = str(item.get("url") or "")
                if not apply_url:
                    continue
                posted_at = None
                raw_date = item.get("publication_date")
                if isinstance(raw_date, str):
                    try:
                        posted_at = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                    except ValueError:
                        posted_at = None
                tags = [str(t) for t in item.get("tags") or [] if isinstance(t, str)]
                jobs.append(
                    JobDTO(
                        title=str(item.get("title") or "Untitled"),
                        description=str(item.get("description") or ""),
                        apply_url=apply_url,
                        canonical_url=apply_url,
                        company_name=str(item.get("company_name") or ""),
                        location=str(item.get("candidate_required_location") or ""),
                        remote_type="remote",
                        region="remote_global",
                        posted_at=posted_at,
                        tags=tags,
                        skills=tags[:10],
                        external_id=str(item.get("id") or ""),
                    )
                )
        for job in jobs:
            yield job

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime

import httpx

from app.modules.ingestion.base import JobSourceAdapter
from app.modules.ingestion.dto import JobDTO

API_URL = "https://remoteok.com/api"


class RemoteOKAdapter(JobSourceAdapter):
    name = "remoteok"

    async def fetch(self, cursor: str | None = None) -> AsyncIterator[JobDTO]:
        _ = cursor
        async with httpx.AsyncClient(
            timeout=30, headers={"User-Agent": "MyJobPortal/0.1"}
        ) as client:
            response = await client.get(API_URL)
            response.raise_for_status()
            payload = response.json()

        jobs: list[JobDTO] = []
        if isinstance(payload, list):
            for item in payload:
                if not isinstance(item, dict) or "slug" not in item:
                    continue
                apply_url = str(item.get("url") or "")
                if not apply_url:
                    continue
                posted_at = None
                raw_date = item.get("date")
                if isinstance(raw_date, str):
                    try:
                        posted_at = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                    except ValueError:
                        posted_at = None
                tags = [str(t) for t in item.get("tags") or [] if isinstance(t, str)]
                jobs.append(
                    JobDTO(
                        title=str(item.get("position") or "Untitled"),
                        description=str(item.get("description") or ""),
                        apply_url=apply_url,
                        canonical_url=apply_url,
                        company_name=str(item.get("company") or ""),
                        location=str(item.get("location") or ""),
                        remote_type="remote",
                        region="remote_global",
                        posted_at=posted_at,
                        tags=tags,
                        skills=tags[:10],
                        external_id=str(item.get("id") or item.get("slug") or ""),
                    )
                )
        for job in jobs:
            yield job

"""
Crawl API Router — web import endpoints.

POST /projects/{id}/crawl/preview   — fetch 1 page, extract + guess selectors
POST /projects/{id}/crawl/run       — crawl N chương background, import via paste pipeline
GET  /projects/{id}/crawl/status/{task_id} — poll crawl progress
"""

import logging
from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger("novelflow.api.crawl")

router = APIRouter()


class CrawlPreviewRequest(BaseModel):
    url: str
    content_selector: str = ""
    title_selector: str = ""
    next_selector: str = ""


class CrawlRunRequest(BaseModel):
    url: str
    content_selector: str = ""
    next_selector: str = ""
    start: int = 1
    count: int = Field(default=10, ge=1, le=200)
    delay: float = Field(default=1.5, ge=0.5, le=30.0)
    import_as: str = "source"


# Reuse the existing task tracking mechanism from api/translation.py
_task_status: dict[str, dict] = {}


def _create_task_id() -> str:
    import uuid
    return f"crawl_{uuid.uuid4().hex[:12]}"


@router.post("/projects/{project_id}/crawl/preview")
async def crawl_preview(project_id: str, data: CrawlPreviewRequest):
    """Fetch one page and preview extracted content + guessed selectors."""
    from orchestration.project_manager import get_project_manager
    from crawl.web_crawler import WebCrawler, CrawlBlocked, CrawlParseError

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    crawler = WebCrawler()
    crawler._base_url = data.url  # so extract() can resolve relative next_url
    try:
        html = await crawler.fetch(data.url)
    except CrawlBlocked as e:
        raise HTTPException(status_code=422, detail=str(e))

    try:
        extracted = crawler.extract(html, data.content_selector, data.title_selector)
    except CrawlParseError as e:
        raise HTTPException(status_code=422, detail=str(e))

    guessed = crawler.guess_selectors(html)

    return {
        "title": extracted.get("title", ""),
        "text_preview": extracted.get("text", "")[:2000],
        "char_count": len(extracted.get("text", "")),
        "next_url": extracted.get("next_url", ""),
        "guessed": guessed,
    }


@router.post("/projects/{project_id}/crawl/run")
async def crawl_run(project_id: str, data: CrawlRunRequest):
    """Crawl N chapters in background, import via paste pipeline."""
    from orchestration.project_manager import get_project_manager

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    from crawl.web_crawler import WebCrawler, CrawlBlocked

    task_id = _create_task_id()
    _task_status[task_id] = {
        "status": "running",
        "progress": 0,
        "total": data.count,
        "phase": "crawling",
        "step": "Starting...",
        "result": None,
        "error": None,
    }

    async def crawl_task():
        crawler = WebCrawler()
        file_id = None
        try:
            async def on_progress(current: int, total: int, title: str):
                _task_status[task_id]["progress"] = current
                _task_status[task_id]["step"] = f"Chapter {current}/{total}: {title[:60]}"

            chapters = await crawler.crawl_sequential(
                start_url=data.url,
                content_selector=data.content_selector,
                next_selector=data.next_selector,
                count=data.count,
                delay=data.delay,
                on_progress=on_progress,
            )

            if not chapters:
                _task_status[task_id]["status"] = "failed"
                _task_status[task_id]["error"] = "No chapters were crawled."
                _task_status[task_id]["step"] = "Failed: empty result"
                return

            # Merge chapters: each preceded by a heading line for chapter detection
            merged_lines = []
            for ch in chapters:
                merged_lines.append(f"# {ch['title']} #")
                merged_lines.append("")
                merged_lines.append(ch["text"])
            merged_text = "\n".join(merged_lines)

            # Import through the shared paste pipeline
            _task_status[task_id]["step"] = "Importing into project..."
            _task_status[task_id]["phase"] = "importing"

            from api.router import _save_paste
            result = await _save_paste(project, merged_text, title=chapters[0].get("title", "crawled"))
            file_id = result["file_id"]

            _task_status[task_id]["status"] = "completed"
            _task_status[task_id]["progress"] = len(chapters)
            _task_status[task_id]["step"] = f"Done: {len(chapters)} chapters, file_id={file_id}"
            _task_status[task_id]["result"] = {
                "file_id": file_id,
                "chapters": len(chapters),
                "original_name": result["original_name"],
            }

        except CrawlBlocked as e:
            _task_status[task_id]["status"] = "failed"
            _task_status[task_id]["error"] = str(e)
            _task_status[task_id]["step"] = "Blocked by anti-bot protection"
        except Exception as e:
            logger.exception("Crawl task failed")
            _task_status[task_id]["status"] = "failed"
            _task_status[task_id]["error"] = str(e)
            _task_status[task_id]["step"] = f"Error: {e}"
        finally:
            await crawler.close()

    import asyncio
    asyncio.create_task(crawl_task())

    return {"task_id": task_id}


@router.get("/projects/{project_id}/crawl/status/{task_id}")
async def crawl_status(project_id: str, task_id: str):
    """Get crawl task status."""
    status = _task_status.get(task_id)
    if not status:
        raise HTTPException(status_code=404, detail="Task not found")
    return status

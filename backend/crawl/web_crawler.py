"""
Web Crawler — fetch and extract novel chapter content from web pages.

Design:
- Code only, NO AI. Deterministic extraction via CSS selectors or auto-guess.
- Reuses existing paste pipeline — output text that feeds directly into the
  same TxtParser + ChunkBuilder path as /paste.
- Runtime-agnostic: runs via httpx on the backend (works in Electron and web-dev).
  Phase 2 "Mở Tab" (webview) will go through adapters/desktop.ts.
- Respects sites: rate-limit, clear User-Agent, stops on challenge/403.
"""

import asyncio
import logging
import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag

logger = logging.getLogger("novelflow.crawl")

# ─── Constants ───────────────────────────────────────────────

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 "
    "NovelFlowPersonalReader/1.0"
)

# Only SPECIFIC challenge-page markers. Do NOT include bare "cloudflare" /
# "ddos protection" — those appear in the footer/scripts of countless sites that
# are fronted by Cloudflare CDN but serve content normally (false positives).
CHALLENGE_KEYWORDS = [
    "cf-browser-verification",
    "cf-challenge",
    "just a moment...",
    "attention required! | cloudflare",
    "checking your browser before accessing",
    "enable javascript and cookies to continue",
]

MAX_COUNT = 200
MIN_DELAY = 0.5
MAX_DELAY = 30.0
MAX_TOTAL_BYTES = 5 * 1024 * 1024  # 5 MB


# ─── Custom Errors ───────────────────────────────────────────

class CrawlBlocked(Exception):
    """Raised when the target is behind a challenge (Cloudflare, etc.)."""

    def __init__(self, url: str, detail: str = ""):
        self.url = url
        self.detail = detail or "Website is behind anti-bot protection."
        super().__init__(self.detail)


class CrawlParseError(Exception):
    """Raised when content extraction fails."""

    def __init__(self, url: str, detail: str = ""):
        self.url = url
        self.detail = detail or "Could not extract content from page."
        super().__init__(self.detail)


# ─── Heuristics ──────────────────────────────────────────────

_CONTENT_PRIORITY_CLASSES = [
    "chapter-content", "chapter_content", "content", "chapter",
    "article", "entry", "read", "story", "novel", "text",
    "chapter-body", "chapter_body", "story-content", "story_content",
    "entry-content", "entry_content",
]

_CONTENT_PRIORITY_IDS = _CONTENT_PRIORITY_CLASSES  # same pool for id

_NEXT_TEXT_PATTERNS = re.compile(
    r"^(?:next|tiếp|next\s*chapter|chương\s*sau|chap\s*sau|»|›|>>|→|»|›)$",
    re.IGNORECASE,
)


def _detect_blocked(html: str) -> bool:
    """Return True if the page looks like a bot challenge."""
    lower = html.lower()
    for kw in CHALLENGE_KEYWORDS:
        if kw in lower:
            return True
    return False


def _find_content_container(soup: BeautifulSoup) -> Tag | None:
    """Auto-guess the main content container by scanning div/article/section.

    Heuristic:
    1. Look for elements with id/class matching known content keywords.
    2. Fallback: the element whose <p> children have the most total text.
    3. Last resort: the whole body.
    """
    # Phase 1: match by id/class keywords
    candidates = []
    for tag in soup.find_all(["div", "article", "section", "main"]):
        tag_id = (tag.get("id") or "").lower()
        classes = " ".join(tag.get("class") or []).lower()
        combined = f"{tag_id} {classes}"
        priority = 0
        for kw in _CONTENT_PRIORITY_CLASSES:
            if kw in combined:
                priority += 1
        if priority > 0:
            candidates.append((priority, tag))

    # Sort by priority desc, then depth asc (higher priority first)
    candidates.sort(key=lambda x: (-x[0], _depth(x[1])))

    if candidates:
        return candidates[0][1]

    # Phase 2: find the element with most <p> text
    best_tag = None
    best_text_len = 0
    for tag in soup.find_all(["div", "article", "section", "main"]):
        p_text = sum(len(p.get_text(strip=True)) for p in tag.find_all("p"))
        if p_text > best_text_len:
            best_text_len = p_text
            best_tag = tag

    if best_tag and best_text_len > 100:
        return best_tag

    # Phase 3: body
    return soup.find("body") or soup


def _find_title(soup: BeautifulSoup, title_selector: str = "") -> str:
    """Extract page title."""
    if title_selector:
        el = soup.select_one(title_selector)
        if el:
            return el.get_text(strip=True)
    # Try h1, h2, or <title>
    for tag in ["h1", "h2"]:
        el = soup.find(tag)
        if el and el.get_text(strip=True):
            return el.get_text(strip=True)
    title_tag = soup.find("title")
    if title_tag:
        text = title_tag.get_text(strip=True)
        # Truncate at common separators
        for sep in [" - ", " | ", " — ", " – "]:
            if sep in text:
                text = text.split(sep, 1)[-1].strip()
        return text
    return ""


def _find_next_url(soup: BeautifulSoup, base_url: str, next_selector: str = "") -> str | None:
    """Find the next chapter URL."""
    if next_selector:
        el = soup.select_one(next_selector)
        if el:
            href = el.get("href") or ""
            return urljoin(base_url, href) if href else None

    # Brute-force: look for <a> with rel="next", then by text patterns
    for a in soup.find_all("a", href=True):
        rel = (a.get("rel") or [])
        if "next" in rel:
            return urljoin(base_url, a["href"])

    for a in soup.find_all("a", href=True):
        text = a.get_text(strip=True)
        if _NEXT_TEXT_PATTERNS.match(text):
            return urljoin(base_url, a["href"])
        # Also check title/aria-label
        aria = (a.get("aria-label") or "").strip()
        title = (a.get("title") or "").strip()
        if _NEXT_TEXT_PATTERNS.match(aria) or _NEXT_TEXT_PATTERNS.match(title):
            return urljoin(base_url, a["href"])

    return None


def _build_selector(tag: Tag) -> str:
    """Build a CSS selector string from a tag (tag#id or tag.class)."""
    tag_name = tag.name
    tag_id = tag.get("id")
    if tag_id:
        return f"{tag_name}#{tag_id}"
    classes = tag.get("class")
    if classes:
        return f"{tag_name}.{'.'.join(classes)}"
    return tag_name


def _normalize_url(url: str) -> str:
    """Normalize URL for visited-set dedup (strip fragment, trailing slash)."""
    parsed = urlparse(url)
    normalized = f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"
    if parsed.query:
        normalized += f"?{parsed.query}"
    return normalized


def _depth(tag: Tag) -> int:
    """Count depth of a tag in the DOM tree."""
    d = 0
    while tag.parent:
        d += 1
        tag = tag.parent
    return d


# ─── WebCrawler ──────────────────────────────────────────────

class WebCrawler:
    """Fetch and extract novel chapter content from web pages."""

    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 20.0,
    ):
        self._user_agent = user_agent
        self._timeout = timeout

    # ─── Public API ────────────────────────────────────────────

    async def fetch(self, url: str) -> str:
        """Fetch a URL and return the HTML text.

        Raises CrawlBlocked if the page appears to be a bot challenge.
        """
        headers = {
            "User-Agent": self._user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,vi;q=0.8,ja;q=0.7,zh;q=0.6",
        }
        async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers)

        if resp.status_code == 403:
            raise CrawlBlocked(url, f"HTTP 403 Forbidden: {url}")

        # Detect challenge pages
        if _detect_blocked(resp.text):
            raise CrawlBlocked(
                url,
                f"Anti-bot challenge detected at {url}. "
                "Try \"Mở Tab\" mode (coming soon) or open the page in your browser manually.",
            )

        # Handle encoding for CJK sites
        if resp.encoding and resp.encoding.lower() not in ("utf-8", "utf8"):
            # Try to respect the declared encoding
            pass  # httpx handles this

        return resp.text

    def extract(
        self,
        html: str,
        content_selector: str = "",
        title_selector: str = "",
    ) -> dict:
        """Extract title, text, and next_url from HTML.

        Returns:
            {"title": str, "text": str, "next_url": str | None}
        """
        soup = BeautifulSoup(html, "html.parser")

        # Content
        content_tag = None
        if content_selector:
            content_tag = soup.select_one(content_selector)
        if content_tag is None:
            content_tag = _find_content_container(soup)

        if content_tag is None:
            raise CrawlParseError("", "Could not locate content in page.")

        # Extract text: get <p> text from within the content container
        # (or all text if no <p> tags)
        p_tags = content_tag.find_all("p")
        if p_tags:
            text = "\n\n".join(p.get_text(strip=True) for p in p_tags if p.get_text(strip=True))
        else:
            text = content_tag.get_text("\n", strip=True)

        if not text:
            raise CrawlParseError("", "Content container is empty.")

        # Title
        title = _find_title(soup, title_selector)

        # Next URL
        base_url = self._base_url if hasattr(self, "_base_url") else ""
        next_url = _find_next_url(soup, base_url)

        return {
            "title": title,
            "text": text,
            "next_url": next_url,
        }

    def guess_selectors(self, html: str) -> dict:
        """Guess CSS selectors for content, title, and next link.

        Returns:
            {"content_selector": str, "title_selector": str, "next_selector": str}
        """
        soup = BeautifulSoup(html, "html.parser")

        # Content selector
        content_tag = _find_content_container(soup)
        content_selector = _build_selector(content_tag) if content_tag else ""

        # Title selector: look for the <h1> or <title> inside content area
        if content_tag:
            h1 = content_tag.find(["h1", "h2"])
            if h1 and h1.get("id"):
                title_selector = f"#{h1['id']}"
            else:
                title_selector = ""
        else:
            h1 = soup.find(["h1", "h2"])
            title_selector = f"#{h1['id']}" if h1 and h1.get("id") else ""

        # Next selector — only suggest a selector SPECIFIC enough to be useful
        # (has id/class). A bare "a" selector matches the first link on the page,
        # which is almost always wrong; leave it empty so crawl-time auto-detect
        # (rel=next + next-text patterns) handles it robustly instead.
        next_sel = ""
        next_a = None
        for a in soup.find_all("a", href=True):
            if _NEXT_TEXT_PATTERNS.match(a.get_text(strip=True)):
                next_a = a
                break
        if next_a is None:
            next_a = soup.find("a", attrs={"rel": "next"})
        if next_a is not None:
            candidate = _build_selector(next_a)
            if candidate != next_a.name:  # only if it carries an id or class
                next_sel = candidate

        return {
            "content_selector": content_selector,
            "title_selector": title_selector,
            "next_selector": next_sel,
        }

    async def crawl_sequential(
        self,
        start_url: str,
        content_selector: str = "",
        next_selector: str = "",
        count: int = 10,
        delay: float = 1.5,
        on_progress=None,
    ) -> list[dict]:
        """Crawl a sequence of chapters starting from start_url.

        Args:
            start_url: first chapter URL
            content_selector: CSS selector for content (empty = auto-guess)
            next_selector: CSS selector for next link (empty = auto-detect)
            count: max chapters to crawl (clamped 1..200)
            delay: seconds between requests (clamped 0.5..30)
            on_progress: async callback (current, total, title) or None

        Returns:
            list of {"index": int, "title": str, "text": str, "url": str}

        Raises:
            CrawlBlocked: if any page is blocked
        """
        count = max(1, min(count, MAX_COUNT))
        delay = max(MIN_DELAY, min(delay, MAX_DELAY))

        self._base_url = start_url
        results: list[dict] = []
        visited: set[str] = set()
        url = start_url
        total_bytes = 0
        chapter_index = 0

        for i in range(count):
            normalized = _normalize_url(url)
            if normalized in visited:
                logger.warning(f"Loop detected: {normalized} already visited. Stopping.")
                break
            visited.add(normalized)

            # Fetch
            self._base_url = url  # for urljoin in extract
            html = await self.fetch(url)

            # Extract (a parse failure mid-crawl stops the loop but keeps
            # everything fetched so far — don't lose prior chapters)
            try:
                extracted = self.extract(html, content_selector=content_selector)
            except CrawlParseError:
                logger.warning(f"Parse failed at {url}; stopping with {len(results)} chapters.")
                break
            title = extracted.get("title", "") or f"Chương {chapter_index + 1}"
            text = extracted.get("text", "")
            next_url = extracted.get("next_url")

            if not text:
                logger.warning(f"No text extracted from {url}, skipping.")
                break

            # Update total bytes
            text_bytes = len(text.encode("utf-8"))
            total_bytes += text_bytes
            if total_bytes > MAX_TOTAL_BYTES:
                logger.warning(f"Total content exceeded {MAX_TOTAL_BYTES} bytes, stopping.")
                break

            chapter_index += 1
            results.append({
                "index": chapter_index,
                "title": title,
                "text": text,
                "url": url,
            })

            if on_progress:
                await on_progress(chapter_index, count, title)

            # Determine next URL
            if next_selector:
                # Use the selector even if extract didn't find one
                soup = BeautifulSoup(html, "html.parser")
                el = soup.select_one(next_selector)
                if el:
                    href = el.get("href") or ""
                    next_url = urljoin(url, href) if href else None

            if not next_url:
                logger.info(f"No next chapter link found at {url}. Done.")
                break

            url = next_url

            # Delay
            if i < count - 1 and next_url:
                await asyncio.sleep(delay)

        return results

    async def close(self):
        """Cleanup (no-op for httpx, kept for interface compatibility)."""
        pass

import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura
from bs4 import BeautifulSoup
from starlette.concurrency import run_in_threadpool

from app.services.documents.content import ExtractionError
from app.services.documents.normalize import clean_text

MAX_PAGE_BYTES = 3 * 1024 * 1024
MAX_REDIRECTS = 3
MIN_CONTENT_CHARS = 200
# Sites like Wikipedia reject generic clients and ask for a descriptive agent
USER_AGENT = "LearnHub/1.0 (+https://github.com/ngvantruong05/learn-hub-be)"


def check_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ExtractionError("Chỉ hỗ trợ liên kết http và https.")


async def extract_web_page(url: str) -> tuple[str | None, str]:
    """Returns the page title and its main content as markdown-like text."""
    html = await _fetch_page(url)
    title, text = await run_in_threadpool(_extract_main_content, html, url)
    text = clean_text(text)
    if len(text) < MIN_CONTENT_CHARS:
        raise ExtractionError("Trang web này có quá ít nội dung đọc được.")
    return title, text


def _extract_main_content(html: str, url: str) -> tuple[str | None, str]:
    text = trafilatura.extract(
        html,
        url=url,
        output_format="markdown",
        include_tables=True,
        include_comments=False,
        favor_recall=True,
    )
    metadata = trafilatura.extract_metadata(html, default_url=url)
    title = metadata.title if metadata else None

    if text and len(text) >= MIN_CONTENT_CHARS:
        return title, text

    # Fallback for pages trafilatura cannot parse
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
        tag.decompose()
    root = soup.find("article") or soup.find("main") or soup.body or soup
    return title or (soup.title.string if soup.title else None), root.get_text("\n", strip=True)


async def _fetch_page(url: str) -> str:
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            await _ensure_public_host(url)
            headers = {"User-Agent": USER_AGENT}
            async with client.stream("GET", url, headers=headers) as resp:
                if resp.is_redirect:
                    url = urljoin(url, resp.headers.get("location", ""))
                    continue
                if resp.status_code != 200:
                    raise ExtractionError(f"Không mở được liên kết (HTTP {resp.status_code}).")
                if "html" not in resp.headers.get("content-type", ""):
                    raise ExtractionError("Liên kết này không dẫn tới trang web.")

                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_PAGE_BYTES:
                        raise ExtractionError("Trang web quá lớn.")
                return body.decode(resp.encoding or "utf-8", errors="ignore")

    raise ExtractionError("Liên kết chuyển hướng quá nhiều lần.")


async def _ensure_public_host(url: str) -> None:
    """Blocks localhost, private networks and cloud metadata addresses (SSRF)."""
    check_url(url)
    hostname = urlparse(url).hostname
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(hostname, None)
    except socket.gaierror as e:
        raise ExtractionError("Không tìm thấy tên miền của liên kết.") from e

    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ExtractionError("Không hỗ trợ liên kết này.")

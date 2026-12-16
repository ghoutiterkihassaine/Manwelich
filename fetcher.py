"""Download a web page and turn it into clean text or extract links."""
import hashlib
import re
import warnings
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (paperwork-helper-agent; learning project)"}


def _get_with_ssl_fallback(url: str) -> httpx.Response:
    """Fetch a URL, retrying with verify=False only if the server has an incomplete SSL chain."""
    try:
        response = httpx.get(url, headers=HEADERS, timeout=30, follow_redirects=True)
    except httpx.ConnectError as error:
        if "CERTIFICATE_VERIFY_FAILED" not in str(error):
            raise
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            response = httpx.get(
                url, headers=HEADERS, timeout=30, follow_redirects=True, verify=False
            )
    response.raise_for_status()
    return response


def _extract_meta_refresh_url(html: str, base_url: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for meta in soup.find_all("meta", attrs={"http-equiv": True}):
        if str(meta.get("http-equiv", "")).lower() != "refresh":
            continue
        content = str(meta.get("content", ""))
        match = re.search(r"url\s*=\s*['\"]?([^'\";\s]+)", content, flags=re.IGNORECASE)
        if match:
            return urljoin(base_url, match.group(1).strip())
    return None


def _get_response(url: str, max_meta_redirects: int = 3) -> httpx.Response:
    """Fetch a URL, handling incomplete SSL chains and HTML meta-refresh redirects."""
    current_url = url
    seen: set[str] = set()
    for _ in range(max_meta_redirects + 1):
        response = _get_with_ssl_fallback(current_url)
        final_url = str(response.url)
        next_url = _extract_meta_refresh_url(response.text, final_url)
        if not next_url or next_url in seen or next_url == final_url:
            return response
        seen.add(final_url)
        current_url = next_url
    return response


def _soup_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript"]):
        tag.decompose()  # remove menus, scripts, etc.
    lines = (line.strip() for line in soup.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)


def fetch_page(url: str) -> dict:
    response = _get_response(url)
    final_url = str(response.url)
    text = _soup_to_text(response.text)

    # Classic frameset sites (like JORADP) put actual content inside <frame src="...">
    if len(text) < 50:
        soup = BeautifulSoup(response.text, "html.parser")
        frame_texts: list[str] = []
        base_host = urlparse(final_url).hostname
        for frame in soup.find_all(["frame", "iframe"], src=True)[:4]:
            frame_url = urljoin(final_url, frame["src"].strip())
            if urlparse(frame_url).hostname != base_host:
                continue
            try:
                frame_resp = _get_response(frame_url)
                chunk = _soup_to_text(frame_resp.text)
                if chunk:
                    frame_texts.append(chunk)
            except Exception:
                continue
        if frame_texts:
            text = "\n\n".join(frame_texts)

    return {
        "url": final_url,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        # the hash lets us detect later if the page changed
        "content_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "text": text,
    }


def fetch_links(url: str, limit: int = 60) -> list[dict[str, str]]:
    """Return unique HTTP(S) links (including frames) found on a page."""
    response = _get_response(url)
    base_url = str(response.url)
    soup = BeautifulSoup(response.text, "html.parser")
    seen: set[str] = set()
    links: list[dict[str, str]] = []

    for anchor in soup.find_all("a", href=True):
        full_url = urljoin(base_url, anchor["href"].strip()).split("#", 1)[0]
        parsed = urlparse(full_url)
        if parsed.scheme not in {"http", "https"} or full_url in seen:
            continue

        label = " ".join(anchor.get_text(" ", strip=True).split())
        if not label:
            continue

        seen.add(full_url)
        links.append({"text": label[:120], "url": full_url})
        if len(links) >= limit:
            return links

    for frame in soup.find_all(["frame", "iframe"], src=True):
        full_url = urljoin(base_url, frame["src"].strip()).split("#", 1)[0]
        parsed = urlparse(full_url)
        if parsed.scheme not in {"http", "https"} or full_url in seen:
            continue
        label = frame.get("name") or frame.get("title") or "Frame"
        seen.add(full_url)
        links.append({"text": str(label)[:120], "url": full_url})
        if len(links) >= limit:
            break

    return links

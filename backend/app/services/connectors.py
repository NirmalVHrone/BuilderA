"""Knowledge connectors: pull pages from Notion and Confluence.

Secrets (Settings → Secrets or backend/.env):
    Notion:      NOTION_TOKEN (an internal integration token; share the pages with the integration)
    Confluence:  CONFLUENCE_BASE_URL (https://your-site.atlassian.net), CONFLUENCE_EMAIL, CONFLUENCE_API_TOKEN
API base URLs can be overridden with NOTION_API_URL / CONFLUENCE_BASE_URL (used for tests or proxies).
"""

import os
import re

import httpx

from .knowledge import html_to_text
from .security import check_url

MAX_PAGES = 100


def _need(*names: str) -> None:
    missing = [n for n in names if not os.getenv(n)]
    if missing:
        raise ValueError(f"Missing {', '.join(missing)} — add it under Settings → Secrets.")


# ---------------------------------------------------------------- Notion


def notion_page_id(ref: str) -> str:
    """Accepts a page link (…/Page-Title-<id>) or an id with or without dashes; returns the dashed id."""
    path = ref.strip().split("?")[0].split("#")[0].rstrip("/").replace("-", "").lower()
    m = re.search(r"([0-9a-f]{32})$", path)
    if not m:
        raise ValueError("That doesn't look like a Notion page link or id")
    raw = m.group(1)
    return f"{raw[:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}-{raw[20:]}"


def _rich(rt: list) -> str:
    return "".join(x.get("plain_text", "") for x in rt or [])


def _notion_block_text(block: dict) -> str:
    t = block.get("type", "")
    data = block.get(t, {}) or {}
    text = _rich(data.get("rich_text", []))
    prefix = {"heading_1": "# ", "heading_2": "## ", "heading_3": "### ", "bulleted_list_item": "- ", "numbered_list_item": "1. ", "to_do": "- [ ] ", "quote": "> "}.get(t, "")
    if t == "child_page":
        return f"## {data.get('title', '')}"
    if t == "code":
        return f"```\n{text}\n```"
    if t == "table_row":
        return " | ".join(_rich(cell) for cell in data.get("cells", []))
    return prefix + text if text else ""


def fetch_notion(ref: str, include_children: bool = True) -> list[tuple[str, str]]:
    """Returns [(page_title, text)] for the page and (optionally) its sub-pages."""
    _need("NOTION_TOKEN")
    api = os.getenv("NOTION_API_URL", "https://api.notion.com").rstrip("/")
    check_url(api, "Notion")
    headers = {"Authorization": f"Bearer {os.environ['NOTION_TOKEN']}", "Notion-Version": "2022-06-28"}
    pages: list[tuple[str, str]] = []
    queue, seen = [notion_page_id(ref)], set()
    with httpx.Client(timeout=30, headers=headers) as client:
        while queue and len(pages) < MAX_PAGES:
            pid = queue.pop(0)
            if pid in seen:
                continue
            seen.add(pid)
            meta = client.get(f"{api}/v1/pages/{pid}")
            if meta.status_code in (403, 404):
                if not pages:  # the page the user asked for
                    raise ValueError("Notion page not found — share it with your integration (••• → Connections).")
                continue  # a sub-page the integration can't see: skip it
            meta.raise_for_status()
            props = meta.json().get("properties", {})
            title = next((_rich(p.get("title", [])) for p in props.values() if p.get("type") == "title"), "") or "Untitled"
            lines: list[str] = []

            def walk(block_id: str, depth: int = 0) -> None:
                cursor = None
                while True:
                    r = client.get(f"{api}/v1/blocks/{block_id}/children", params={"page_size": 100, **({"start_cursor": cursor} if cursor else {})})
                    r.raise_for_status()
                    data = r.json()
                    for b in data.get("results", []):
                        if b.get("type") == "child_page":
                            if include_children:
                                queue.append(notion_page_id(b["id"]))
                            continue
                        line = _notion_block_text(b)
                        if line:
                            lines.append(("  " * depth) + line)
                        if b.get("has_children") and depth < 3:
                            walk(b["id"], depth + 1)
                    if not data.get("has_more"):
                        break
                    cursor = data.get("next_cursor")

            walk(pid)
            pages.append((title, "\n".join(lines)))
    return pages


# ---------------------------------------------------------------- Confluence


def fetch_confluence(ref: str) -> list[tuple[str, str]]:
    """`ref` is a page URL, a page id, or a space key (SPACE:KEY or a /spaces/KEY URL). Returns [(title, text)]."""
    _need("CONFLUENCE_BASE_URL", "CONFLUENCE_EMAIL", "CONFLUENCE_API_TOKEN")
    base = os.environ["CONFLUENCE_BASE_URL"].rstrip("/")
    check_url(base, "Confluence")
    auth = (os.environ["CONFLUENCE_EMAIL"], os.environ["CONFLUENCE_API_TOKEN"])
    page = re.search(r"/pages/(\d+)", ref) or re.fullmatch(r"(\d+)", ref.strip())
    space = re.search(r"/spaces/([^/]+)", ref) or re.fullmatch(r"(?:SPACE:)?([A-Za-z0-9~_-]+)", ref.strip()) if not page else None
    out: list[tuple[str, str]] = []
    with httpx.Client(timeout=30, auth=auth) as client:
        if page:
            r = client.get(f"{base}/wiki/rest/api/content/{page.group(1)}", params={"expand": "body.storage"})
            if r.status_code == 404:
                raise ValueError("Confluence page not found (check the link and that your account can see it).")
            r.raise_for_status()
            d = r.json()
            out.append((d.get("title", ""), html_to_text(d.get("body", {}).get("storage", {}).get("value", ""))[1]))
        elif space:
            start = 0
            while len(out) < MAX_PAGES:
                r = client.get(f"{base}/wiki/rest/api/content", params={"spaceKey": space.group(1), "type": "page", "expand": "body.storage", "limit": 25, "start": start})
                r.raise_for_status()
                results = r.json().get("results", [])
                for d in results:
                    out.append((d.get("title", ""), html_to_text(d.get("body", {}).get("storage", {}).get("value", ""))[1]))
                if len(results) < 25:
                    break
                start += 25
        else:
            raise ValueError("Give a Confluence page link, a page id, or SPACE:KEY")
    return out

"""Step 1 of the pipeline: download TİTCK's drug recall announcements.

Source: https://www.titck.gov.tr/duyuru?aramaTipi=geriCekme (public announcements).
Every announcement is saved exactly as published, one JSON object per line, in
data/raw/announcements.jsonl. Nothing is cleaned here: the raw text is the evidence
that every later cleaning step can be checked against.

The scraper is polite: one request per second, a timeout, a few retries with a growing
wait, and it skips announcements that are already saved, so it can be stopped and rerun.
"""

import json
import os
import re
import time
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

BASE = "https://www.titck.gov.tr"
LIST_URL = BASE + "/duyuru?aramaTipi=geriCekme&page={page}"
HEADERS = {"User-Agent": "RecallGuard student project (COE203, Istinye University)"}
DELAY_SECONDS = 1.0
MAX_PAGES = 80
RETRY_WAITS = [2, 4, 8]


class FetchError(Exception):
    """A page could not be downloaded even after retrying."""


def download(session, url):
    for attempt, wait in enumerate([0] + RETRY_WAITS):
        if wait:
            time.sleep(wait)
        try:
            response = session.get(url, headers=HEADERS, timeout=(5, 20))
        except requests.RequestException as error:
            last = str(error)
            continue
        if response.status_code == 200:
            time.sleep(DELAY_SECONDS)
            return response.text
        if response.status_code in (403, 404):
            raise FetchError(f"{url} answered {response.status_code}")
        last = f"status {response.status_code}"
    raise FetchError(f"{url} failed after {len(RETRY_WAITS) + 1} tries ({last})")


DATE_PATTERN = re.compile(r"\b\d{2}\.\d{2}\.\d{4}\b")


def announcement_links(html):
    """(link, date shown on the list page) for every announcement on one list page."""
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for anchor in soup.select('a[href*="/duyuru/"]'):
        href = anchor.get("href", "")
        if "aramaTipi" in href or href.rstrip("/").endswith("/duyuru"):
            continue
        if href.startswith("/"):
            href = BASE + href
        date = DATE_PATTERN.search(anchor.get_text(" ", strip=True))
        if href not in found or (found[href] is None and date):
            found[href] = date.group(0) if date else None
    return list(found.items())


def parse_announcement(url, html):
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one("h1.detail-title")
    date = soup.select_one(".doc-date")
    body = soup.select_one(".v2-detail-body")
    return {
        "url": url,
        "title": title.get_text(" ", strip=True) if title else None,
        "published": date.get_text(" ", strip=True) if date else None,
        "body": body.get_text(" ", strip=True) if body else None,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def saved_urls(path):
    urls = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    urls.add(json.loads(line)["url"])
    return urls


def collect_links(session, log, index_path):
    """Reads every list page. Saves (url, list_date, page) to index_path and returns the urls."""
    index = {}
    for page in range(1, MAX_PAGES + 1):
        found = announcement_links(download(session, LIST_URL.format(page=page)))
        new = [(url, date) for url, date in found if url not in index]
        log(f"list page {page}: {len(new)} announcements")
        if not new:
            break
        for url, date in new:
            index[url] = {"url": url, "list_date": date, "list_page": page}
    with open(index_path, "w", encoding="utf-8") as f:
        for row in index.values():
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return list(index)


def fetch_all(path, index_path, log=print):
    """Downloads every announcement not saved yet. Returns (new, total)."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    session = requests.Session()
    links = collect_links(session, log, index_path)
    done = saved_urls(path)
    todo = [link for link in links if link not in done]
    log(f"{len(links)} announcements listed, {len(done)} already saved, {len(todo)} to download")

    with open(path, "a", encoding="utf-8") as f:
        for number, url in enumerate(todo, 1):
            record = parse_announcement(url, download(session, url))
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            if number % 25 == 0 or number == len(todo):
                log(f"  downloaded {number}/{len(todo)}")
    return len(todo), len(done) + len(todo)

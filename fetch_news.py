#!/usr/bin/env python3
"""Daily news fetcher — RSS/Atom/RDF only, Python standard library.

Fetches public RSS feeds, dedups by article URL, and archives articles
as Markdown files under news/YYYY-MM-DD/ (date in Beijing time).

No third-party packages: urllib + xml.etree.ElementTree only.
"""

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

BEIJING = timezone(timedelta(hours=8))
REPO_ROOT = Path(__file__).resolve().parent
NEWS_DIR = REPO_ROOT / "news"
SEEN_FILE = REPO_ROOT / "seen.json"

MAX_PER_SOURCE = 15
MAX_SEEN = 5000
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

NS_ATOM = "http://www.w3.org/2005/Atom"
NS_RDF = "http://purl.org/rss/1.0/"
NS_DC = "http://purl.org/dc/elements/1.1/"

SOURCES = [
    # World news
    {"name": "BBC News", "url": "https://feeds.bbci.co.uk/news/rss.xml",
     "lang": "en", "category": "world"},
    {"name": "BBC World", "url": "https://feeds.bbci.co.uk/news/world/rss.xml",
     "lang": "en", "category": "world"},
    {"name": "Al Jazeera", "url": "https://www.aljazeera.com/xml/rss/all.xml",
     "lang": "en", "category": "world"},
    {"name": "Guardian World", "url": "https://www.theguardian.com/world/rss",
     "lang": "en", "category": "world"},
    {"name": "France 24", "url": "https://www.france24.com/en/rss",
     "lang": "en", "category": "world"},
    {"name": "DW", "url": "https://rss.dw.com/rdf/rss-en-all",
     "lang": "en", "category": "world"},
    # Stocks
    {"name": "CNBC", "url": "https://www.cnbc.com/id/100003114/device/rss/rss.html",
     "lang": "en", "category": "stocks"},
    {"name": "MarketWatch", "url": "https://feeds.marketwatch.com/marketwatch/topstories/",
     "lang": "en", "category": "stocks"},
    {"name": "Investing.com", "url": "https://www.investing.com/rss/news.rss",
     "lang": "en", "category": "stocks"},
    # Crypto
    {"name": "CoinDesk", "url": "https://www.coindesk.com/arc/outboundfeeds/rss/",
     "lang": "en", "category": "crypto"},
    {"name": "Cointelegraph", "url": "https://cointelegraph.com/rss",
     "lang": "en", "category": "crypto"},
    {"name": "Decrypt", "url": "https://decrypt.co/feed",
     "lang": "en", "category": "crypto"},
    {"name": "The Block", "url": "https://www.theblock.co/rss.xml",
     "lang": "en", "category": "crypto"},
]


def slugify(text):
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[-\s]+", "-", text)
    return text[:100].rstrip("-") or "untitled"


def clean_html(text):
    text = re.sub(r"<[^>]+>", "", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:500]


def yaml_quote(text):
    text = (text or "").replace("\\", "\\\\").replace('"', '\\"')
    text = text.replace("\n", " ").strip()
    return '"%s"' % text


def parse_rss_date(date_str):
    if not date_str:
        return None
    date_str = date_str.strip()
    formats = [
        "%a, %d %b %Y %H:%M:%S %z",
        "%a, %d %b %Y %H:%M:%S %Z",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%d %H:%M:%S",
    ]
    for fmt in formats:
        try:
            parsed = datetime.strptime(date_str, fmt)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed
        except ValueError:
            continue
    return None


def child_text(item, *names):
    for name in names:
        el = item.find(name)
        if el is not None and el.text and el.text.strip():
            return el.text.strip()
    return ""


def extract_link(item):
    link = child_text(item, "link", "{%s}link" % NS_RDF)
    if link:
        return link
    el = item.find("{%s}link" % NS_ATOM)
    if el is not None:
        href = el.get("href", "")
        if href:
            return href.strip()
    return ""


def extract_items(root):
    """Collect items from RSS 2.0, RSS 1.0/RDF and Atom feeds."""
    items = []
    items += root.findall(".//item")
    items += root.findall(".//{%s}item" % NS_RDF)
    items += root.findall(".//{%s}entry" % NS_ATOM)
    return items


def parse_feed(raw):
    root = ET.fromstring(raw.encode("utf-8"))
    articles = []
    for item in extract_items(root):
        title = child_text(
            item, "title", "{%s}title" % NS_RDF, "{%s}title" % NS_ATOM)
        link = extract_link(item)
        if not title or not link:
            continue
        description = child_text(
            item, "description", "{%s}description" % NS_RDF,
            "{%s}summary" % NS_ATOM, "{%s}content" % NS_ATOM)
        date_raw = child_text(
            item, "pubDate", "{%s}date" % NS_DC,
            "{%s}published" % NS_ATOM, "{%s}updated" % NS_ATOM)
        parsed = parse_rss_date(date_raw)
        pub = parsed if parsed else datetime.now(BEIJING)
        articles.append({
            "title": title.strip(),
            "url": link,
            "description": clean_html(description),
            "date": pub.isoformat(),
        })
    # Dedup within this feed by URL, keep order.
    seen = set()
    unique = []
    for article in articles:
        if article["url"] not in seen:
            seen.add(article["url"])
            unique.append(article)
    return unique


def fetch_source(source):
    request = urllib.request.Request(
        source["url"], headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read().decode("utf-8", errors="replace")
    return parse_feed(raw)


def load_seen():
    if not SEEN_FILE.exists():
        return [], set()
    try:
        data = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        urls = [u for u in data if isinstance(u, str)]
        return urls, set(urls)
    except (ValueError, OSError):
        return [], set()


def save_seen(urls):
    SEEN_FILE.write_text(
        json.dumps(urls[-MAX_SEEN:], ensure_ascii=False, indent=1),
        encoding="utf-8")


def save_article(article, source, date_dir):
    source_slug = slugify(source["name"])
    title_slug = slugify(article["title"])
    url_hash = hashlib.md5(article["url"].encode()).hexdigest()[:8]
    fname = "%s_%s.md" % (source_slug, title_slug)
    fpath = date_dir / fname
    if fpath.exists():
        fpath = date_dir / ("%s_%s-%s.md" % (source_slug, title_slug, url_hash))
    title = article["title"].replace("\n", " ").strip()
    content = (
        "---\n"
        "title: %s\n"
        "source: %s\n"
        "url: %s\n"
        "date: %s\n"
        "category: %s\n"
        "lang: %s\n"
        "---\n\n"
        "# %s\n\n"
        "**Source:** [%s](%s)\n"
        "**Date:** %s\n"
        "**Category:** %s\n\n"
        "%s\n"
    ) % (
        yaml_quote(title),
        yaml_quote(source["name"]),
        yaml_quote(article["url"]),
        yaml_quote(article["date"]),
        yaml_quote(source["category"]),
        yaml_quote(source["lang"]),
        title,
        source["name"], article["url"],
        article["date"],
        source["category"],
        article["description"],
    )
    fpath.write_text(content, encoding="utf-8")
    return fpath


def main():
    now = datetime.now(BEIJING)
    today = now.strftime("%Y-%m-%d")
    date_dir = NEWS_DIR / today
    date_dir.mkdir(parents=True, exist_ok=True)
    seen_list, seen_set = load_seen()

    print("Daily news fetch (%s Beijing)" % now.strftime("%Y-%m-%d %H:%M"))
    print("=" * 60)
    total_new = 0
    total_fetched = 0
    for source in SOURCES:
        try:
            articles = fetch_source(source)[:MAX_PER_SOURCE]
        except (urllib.error.URLError, TimeoutError,
                ET.ParseError, ValueError, OSError) as exc:
            print("[!] %s: fetch failed - %s" % (source["name"], exc))
            time.sleep(1)
            continue
        fetched = len(articles)
        total_fetched += fetched
        new_count = 0
        for article in articles:
            if article["url"] in seen_set:
                continue
            save_article(article, source, date_dir)
            seen_set.add(article["url"])
            seen_list.append(article["url"])
            new_count += 1
        total_new += new_count
        print("[+] %s: %d fetched, %d new" % (source["name"], fetched, new_count))
        time.sleep(1)

    save_seen(seen_list)
    print("=" * 60)
    print("Total: %d fetched, %d new saved to news/%s/" % (
        total_fetched, total_new, today))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

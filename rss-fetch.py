#!/usr/bin/env python3
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

CONFIG_PATH = os.path.expanduser("~/.config/rss-feeds.json")
MAX_ITEMS = 20
EXCERPT_CHARS = 750
TIMEOUT = 15

BLOCK_TAGS = {"p", "div", "br", "li", "blockquote", "h1", "h2", "h3", "h4"}
SKIP_TAGS = {"script", "style"}
CONTENT_ENCODED_TAG = "{http://purl.org/rss/1.0/modules/content/}encoded"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
NO_CONTENT_PLACEHOLDER = "(Full article not available in RSS feed — see site)"
FULL_TEXT_MIN_CHARS = 400

# Trailing boilerplate paragraphs some feeds append to content:encoded that
# carry no article text of their own.
TRAILING_BOILERPLATE_RE = re.compile(
    r"\s*<p>\s*The (?:post|article) .*? appeared first on .*?\.\s*</p>\s*$"
    r"|\s*<p>\s*<a[^>]*>\s*Read full article\s*</a>\s*</p>\s*$"
    r"|\s*<p>\s*<a[^>]*>\s*Comments\s*</a>\s*</p>\s*$",
    re.IGNORECASE | re.DOTALL,
)


def strip_trailing_boilerplate(html):
    while True:
        stripped = TRAILING_BOILERPLATE_RE.sub("", html)
        if stripped == html:
            return stripped
        html = stripped


class HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.chunks = []
        self.skip_stack = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in SKIP_TAGS or attrs.get("property") == "schema:name":
            self.skip_stack.append(tag)
        elif tag in BLOCK_TAGS:
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if self.skip_stack and self.skip_stack[-1] == tag:
            self.skip_stack.pop()

    def handle_data(self, data):
        if not self.skip_stack:
            self.chunks.append(data)

    def text(self):
        return "".join(self.chunks)


def html_to_excerpt(html, max_chars=EXCERPT_CHARS):
    parser = HTMLTextExtractor()
    parser.feed(html)
    text = re.sub(r"[ \t]+", " ", parser.text())
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    text = re.sub(r"\s*\n\s*", " ", text)
    if len(text) <= max_chars:
        return text
    truncated = text[:max_chars].rsplit(" ", 1)[0]
    return truncated + "…"


# thehub.ca's RSS feed often carries no real content, just a "The post ...
# appeared first on The Hub." stub. Their article pages render the real body
# inside one or more `mw-more mar-b-40 cms` divs (the WordPress theme's
# "read more" content blocks). Extract those directly as a fallback.
HUB_BODY_DIV_RE = re.compile(r"mw-more mar-b-40 cms")
HUB_BODY_END_MARKERS = ["mw-more mar-b-40 cms", 'mw-more cms"', "ai-article-content", "comments-wrap", "stat-icon-wrap"]
PARAGRAPH_RE = re.compile(r"<p>.*?</p>", re.DOTALL)


def fetch_full_text_thehub(link):
    req = urllib.request.Request(link, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        html = resp.read().decode("utf-8", errors="replace")
    starts = [m.start() for m in HUB_BODY_DIV_RE.finditer(html)]
    paragraphs = []
    for start in starts:
        ends = []
        for marker in HUB_BODY_END_MARKERS:
            m = re.search(re.escape(marker), html[start + 30:])
            if m:
                ends.append(start + 30 + m.start())
        end = min(ends) if ends else start + 4000
        paragraphs.extend(PARAGRAPH_RE.findall(html[start:end]))
    if not paragraphs:
        return ""
    return html_to_excerpt("\n".join(paragraphs))


def fetch_items(url, fetch_full_text=False):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = resp.read()
    root = ET.fromstring(data)
    items = []
    for item in root.iter("item"):
        title_el = item.find("title")
        link_el = item.find("link")
        content_el = item.find(CONTENT_ENCODED_TAG)
        body_tag_el = item.find("body")
        desc_el = item.find("description")
        title = (title_el.text or "").strip() if title_el is not None else ""
        if not title:
            continue
        if content_el is not None and content_el.text:
            body_el = content_el
        elif body_tag_el is not None and body_tag_el.text:
            body_el = body_tag_el
        else:
            body_el = desc_el
        if body_el is not None and body_el.text:
            excerpt = html_to_excerpt(strip_trailing_boilerplate(body_el.text))
        else:
            excerpt = ""
        if fetch_full_text and len(excerpt) < FULL_TEXT_MIN_CHARS and link_el is not None and link_el.text:
            try:
                full_excerpt = fetch_full_text_thehub(link_el.text.strip())
                if len(full_excerpt) > len(excerpt):
                    excerpt = full_excerpt
            except Exception:
                pass
        items.append({"title": title, "excerpt": excerpt or NO_CONTENT_PLACEHOLDER})
    return items[:MAX_ITEMS]


def main():
    with open(CONFIG_PATH) as f:
        feeds = json.load(f)

    for feed in feeds:
        cache_path = os.path.expanduser(feed["cache"])
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        try:
            items = fetch_items(feed["url"], fetch_full_text=feed.get("fetch_full_text", False))
        except Exception as e:
            print(f"{feed['name']}: fetch failed: {e}")
            continue
        if not items:
            print(f"{feed['name']}: no items parsed, keeping existing cache")
            continue
        tmp_path = cache_path + ".tmp"
        with open(tmp_path, "w") as f:
            json.dump(items, f)
        os.replace(tmp_path, cache_path)
        print(f"{feed['name']}: wrote {len(items)} items")


if __name__ == "__main__":
    main()

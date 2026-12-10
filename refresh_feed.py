"""Refresh the public RSS archive from published Serval release notes."""

import argparse
import json
from datetime import datetime, time, timezone
from email.utils import format_datetime
from html import escape
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

SITE = "https://docs.serval.com"
ARCHIVE_THROUGH = "2026-12-04"
FEED = "https://servalhq.github.io/release-notes-rss/release-notes.xml"
RELEASE_PATH = re.compile(r"/sections/release-notes/[A-Z][a-z]{2}-\d{1,2}-\d{4}")
GUID_PREFIX = "urn:serval:release-note:"
HEADING = re.compile(r"^(#{2,4}) (.+)$", re.M)
ENTRY = re.compile(r"^(?:[-*] )?\*\*(.+?)\*\*[:.]?(?: +(.*))?$", re.M)
HIGHLIGHT = re.compile(r"^[-*] +\[(.+?)\]\(#([^)]*)\)", re.M)
FENCE = re.compile(r"^ *(`{3,}|~{3,})[^\n]*\n.*?^ *\1 *$", re.M | re.S)
AREAS = {
    "access": "Access Management",
    "ticketing": "Tickets",
    "help-desk-agent": "Help Desk",
    "knowledge-base": "Knowledge",
    "platform-improvements": "Platform",
    "workflows-and-skills": "Workflows",
    "workflows-and-forms": "Workflows",
    "bug-fixes": "General",
    "improvements": "General",
}


def fetch(url, content_type):
    request = Request(url, headers={"User-Agent": "Serval release notes RSS"})
    with urlopen(request, timeout=30) as response:
        if response.geturl() != url or content_type not in response.headers.get_content_type():
            raise ValueError(f"Unexpected response from {url}")
        data = response.read(10_000_001)
        if len(data) > 10_000_000:
            raise ValueError(f"Response too large from {url}")
        return data


def plain(text):
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return " ".join(re.sub(r"<[^>\n]+>|[*_`]", "", text).split())


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", plain(text).lower()).strip("-")


def release_date(path):
    return datetime.strptime(path.rsplit("/", 1)[1], "%b-%d-%Y").date()


def published_paths():
    root = ET.fromstring(fetch(SITE + "/sitemap.xml", "xml"))
    paths = set()
    for loc in root.findall(".//{*}loc"):
        url = urlsplit(loc.text or "")
        if url.scheme == "https" and url.netloc == "docs.serval.com" and RELEASE_PATH.fullmatch(url.path):
            paths.add(url.path)
    if not paths:
        raise ValueError("The published docs sitemap contains no weekly release notes.")
    return sorted(paths, key=release_date, reverse=True)


def highlight_area(title, area_hint):
    if area_hint and area_hint != "Highlights":
        return area_hint
    for pattern, area in (
        (r"project management|work items", "Project Management"),
        (r"help desk", "Help Desk"),
        (r"\baccess|\bapprov|\bprovision", "Access Management"),
        (r"\bworkflow", "Workflows"),
        (r"\bticket", "Tickets"),
        (r"\bdatabase|\bcmdb", "Databases"),
        (r"\banalytics|\bdashboard", "Analytics"),
        (r"\bcampaign", "Campaigns"),
        (r"\bjourney", "Journeys"),
        (r"\bform", "Forms"),
        (r"\bintegration", "Integrations"),
        (r"\bcatalyst", "Catalyst"),
        (r"\bknowledge", "Knowledge"),
    ):
        if re.search(pattern, title, re.I):
            return area
    return "Platform"


class ReleaseAreas(HTMLParser):
    areas = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta" and attributes.get("name") == "serval-release-areas":
            areas = json.loads(attributes["content"])
            if not isinstance(areas, dict) or not all(
                isinstance(value, str) and value.strip() for value in areas.values()
            ):
                raise ValueError("Invalid published release area assignments.")
            self.areas = areas


def read_week(path, markdown, published_areas=None):
    date = release_date(path)
    heading = re.search(r"^# (.+)$", markdown, re.M)
    if not heading or datetime.strptime(heading[1], "%B %d, %Y").date() != date:
        raise ValueError(f"Published Markdown title does not match {path}")
    markdown = FENCE.sub("", markdown)
    headings = list(HEADING.finditer(markdown))
    blocks = [
        (len(h[1]), plain(h[2]), markdown[h.end():headings[i + 1].start() if i + 1 < len(headings) else len(markdown)])
        for i, h in enumerate(headings)
    ]
    highlight_blocks = [HIGHLIGHT.findall(body) for _, name, body in blocks if name.casefold() == "highlights"]
    highlights = {slug(anchor): (title, anchor) for block in highlight_blocks for title, anchor in block}
    entries = {}
    area = ""

    def add(title, body, category, anchor=""):
        title = plain(title)
        key = slug(title)
        paragraphs = (p.strip() for p in re.split(r"\n\s*\n", body))
        summary = next((plain(p) for p in paragraphs if p and not p.startswith(("See ", "!", "---", "***", "<"))), "")
        if not key or not summary:
            return
        guid = f"{GUID_PREFIX}{date}-{key}"
        if published_areas is not None:
            category = published_areas.get(guid.removeprefix(GUID_PREFIX), category)
        item = ET.Element("item")
        link = SITE + path + (f"#{quote(anchor)}" if anchor else "")
        for field, value in (
            ("title", title),
            ("link", link),
            ("description", f"<p>{escape(summary)}</p>"),
            ("category", category),
            ("pubDate", format_datetime(datetime.combine(date, time(12), timezone.utc), usegmt=True)),
        ):
            ET.SubElement(item, field).text = value
        ET.SubElement(item, "guid", isPermaLink="false").text = guid
        entries.setdefault(guid, item)

    consumed_highlights = set()
    for level, name, body in blocks:
        key = slug(name)
        if level == 2:
            area = AREAS.get(key, name)
        if key == "highlights":
            continue
        if key in highlights:
            title, anchor = highlights[key]
            add(title, body, highlight_area(title, area), anchor)
            consumed_highlights.add(key)
            continue
        if area == "Highlights" and level > 2:
            add(name, body, highlight_area(name, ""), key)
            continue
        matches = list(ENTRY.finditer(body))
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
            add(match[1], (match[2] or "") + body[match.end():end], area or name, key)
        if not matches:
            add(name, body, area or name, key)
    if highlights.keys() - consumed_highlights:
        missing = ", ".join(sorted(highlights.keys() - consumed_highlights))
        raise ValueError(f"Highlight links without matching sections in {path}: {missing}")
    if not entries:
        raise ValueError(f"No release items found in {path}")
    return entries


def archive(xml):
    root = ET.fromstring(xml)
    channel = root.find("channel")
    if root.tag != "rss" or channel is None or channel.findtext("title") != "Serval Release Notes":
        raise ValueError("Unexpected RSS archive.")
    entries = {}
    for item in channel.findall("item"):
        guid = item.findtext("guid", "")
        if not guid.startswith(GUID_PREFIX) or guid in entries:
            raise ValueError(f"Unexpected or duplicate archive GUID: {guid}")
        entries[guid] = item
    if not entries:
        raise ValueError("The archive is empty.")
    return root, channel, entries


def serialize(root):
    ET.register_namespace("atom", "http://www.w3.org/2005/Atom")
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def refresh(current, paths, load_markdown, areas, archive_through=ARCHIVE_THROUGH):
    root, channel, existing = archive(current)
    newest = max(guid[len(GUID_PREFIX):][:10] for guid in existing)
    if not paths or release_date(paths[0]).isoformat() < newest:
        raise ValueError("The published sitemap is older than the current feed.")
    added = {}
    updated = 0
    for path in paths:
        if release_date(path).isoformat() <= archive_through:
            break
        for guid, item in read_week(path, load_markdown(path), areas).items():
            if guid not in existing:
                added[guid] = item
            elif areas is not None and guid.removeprefix(GUID_PREFIX) in areas:
                current_category = existing[guid].find("category")
                category = item.findtext("category")
                if current_category.text != category:
                    current_category.text = category
                    updated += 1
    if added:
        all_items = {**existing, **added}
        for item in existing.values():
            channel.remove(item)
        for guid in sorted(all_items, key=lambda guid: guid[len(GUID_PREFIX):][:10], reverse=True):
            channel.append(all_items[guid])
    return (serialize(root) if added or updated else current), len(added), updated, len(existing) + len(added)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    current = fetch(FEED, "xml")
    paths = published_paths()
    areas = ReleaseAreas()
    if release_date(paths[0]).isoformat() > ARCHIVE_THROUGH:
        areas.feed(fetch(SITE + "/sections/release-notes", "html").decode("utf-8"))
    payload, added, updated, count = refresh(
        current, paths, lambda path: fetch(SITE + path + ".md", "markdown").decode("utf-8"), areas.areas
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(payload)
    print(f"{added} new items, {updated} updated categories, {count} total")
    print(f"changed={str(payload != current).lower()}")


if __name__ == "__main__":
    main()

"""Replay November 20 from the public notes against the preceding feed snapshot."""

from html import escape
from pathlib import Path
import unittest

from refresh_feed import FEED, GUID_PREFIX, SITE, ReleaseAreas, archive, fetch, refresh, serialize

WEEK = "/sections/release-notes/Nov-20-2026"
WEEK_PREFIX = GUID_PREFIX + "2026-11-20-"
ARCHIVE = Path(__file__).with_name("release-notes.xml")


class RefreshTest(unittest.TestCase):
    def test_signed_out_release_replay(self):
        root, channel, bootstrap = archive(ARCHIVE.read_bytes())
        expected = {guid: item for guid, item in bootstrap.items() if guid.startswith(WEEK_PREFIX)}
        self.assertEqual(len(expected), 19)
        live = archive(fetch(FEED, "xml"))[2]
        self.assertEqual({guid for guid in live if guid.startswith(WEEK_PREFIX)}, expected.keys())
        for guid, item in bootstrap.items():
            if guid.removeprefix(GUID_PREFIX)[:10] >= "2026-11-20":
                channel.remove(item)
        previous = serialize(root)
        markdown = fetch(SITE + WEEK + ".md", "markdown").decode("utf-8")
        rendered, added, _, _ = refresh(previous, [WEEK], lambda _: markdown, None, "2026-11-13")
        self.assertEqual(added, 19)
        replay = archive(rendered)[2]
        self.assertEqual(replay.keys() - archive(previous)[2].keys(), expected.keys())
        for guid, item in expected.items():
            for field in ("title", "category", "link"):
                self.assertEqual(replay[guid].findtext(field), item.findtext(field), guid)
                self.assertEqual(live[guid].findtext(field), item.findtext(field), guid)
        self.assertEqual(refresh(rendered, [WEEK], lambda _: markdown, None, "2026-11-13")[0], rendered)

    def test_reads_explicit_areas_from_public_html(self):
        areas = ReleaseAreas()
        data = '{"2026-12-11-example":"New product & tools"}'
        areas.feed(f'<meta name="serval-release-areas" content="{escape(data, quote=True)}">')
        self.assertEqual(areas.areas, {"2026-12-11-example": "New product & tools"})


if __name__ == "__main__":
    unittest.main()

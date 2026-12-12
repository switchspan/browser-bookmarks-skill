import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import bookmarks as bm


class DedupeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src, self.out, self.log = [str(Path(tmp.name) / f) for f in ("in", "out", "log")]

    def seed(self, urls):
        doc = bm.empty_doc()
        for i, url in enumerate(urls):
            root = "toolbar" if i == 0 else "other"
            doc["roots"][root]["children"].append(
                dict(type="bookmark", id=str(i), title=str(i), url=url, added=i + 1))
        bm.dump_json(doc, self.src)

    def dedupe(self, *flags):
        bm.main(["dedupe", self.src, "-o", self.out, *flags])
        return [n["url"] for _, n in bm.bookmarks(bm.load_doc(self.out))]

    def test_exact_only(self):
        base = "https://example.com/manual"
        urls = [base, base + "#install", base + "#uninstall", base + "/", base + "/index.html",
                "http://example.com/manual", "https://www.example.com/manual",
                "https://example.com:8443/manual", base + "?tag=a&tag=b", base + "?tag=b&tag=a",
                base + "?utm_source=a", base + "?sig=A%2fb%20c&flag"]
        self.seed(urls + [base])
        self.assertEqual(self.dedupe("--log", self.log), urls)
        entry, = bm.load_json(self.log)
        self.assertEqual(entry["kept"]["id"], "0")
        self.assertEqual(entry["removed"]["id"], str(len(urls)))
        with patch.object(bm, "discover_profiles_cached", return_value=[]), patch.object(bm, "load_config", return_value={"personal_domains": [], "work_domains": []}):
            bm.main(["analyze", self.src, "-o", self.out])
        report = bm.load_json(self.out)
        self.assertEqual([g["key"] for g in report["duplicates"]], [base])
        possible = [{c["url"] for c in g["copies"]} for g in report["possible_duplicates"]]
        self.assertTrue(any(set(urls[1:3]) <= group for group in possible))

    def test_possible_requires_log_and_keeps_original_urls(self):
        first = "https://example.com/manual?utm_source=x#install"
        second = "https://example.com/manual#uninstall"
        self.seed([first, second])
        with self.assertRaises(SystemExit):
            self.dedupe("--include-possible")
        self.assertFalse(Path(self.out).exists())
        self.assertEqual(self.dedupe("--include-possible", "--log", self.log, "--strip-tracking"),
                         ["https://example.com/manual#install"])
        entry, = bm.load_json(self.log)
        self.assertEqual(entry["kept"]["url"], first)
        self.assertEqual(entry["removed"]["url"], second)

    def test_raw_query(self):
        url = "HTTPS://example.com/?sig=a%2fb%20x&flag&x=+&x=%20#"
        self.assertEqual(bm.strip_tracking(url), url)
        self.assertEqual(bm.strip_tracking(url.replace("&flag", "&utm_campaign=x&flag")), url)

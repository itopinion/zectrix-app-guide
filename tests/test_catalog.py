"""Regression tests for the catalogue reader; run with Python's unittest."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "catalog.py"
SPEC = importlib.util.spec_from_file_location("catalog", SCRIPT)
catalog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(catalog)


def entry(slug, models, kind, method, title):
    url = "https://www.zectrix.com/developer/projects/" + slug + ".html"
    return ({"name": title, "url": url},
            '<article data-project-id="{}" data-devices="{}" data-kind="{}" data-method="{}">'
            '<p class="project-summary">{}</p><p class="project-dependency">平台参考</p></article>'
            .format(slug, models, kind, method, title + " 应用说明"))


A = entry("cloud", "note4", "sync", "plugin", "日程同步")
B = entry("pet", "note4 note4c", "firmware", "service", "桌面宠物")
C = entry("new", "note", "unknown", "plugin", "设计")


def html(index, cards=None):
    listing = {"mainEntity": {"@type": "ItemList", "itemListElement": [e[0] for e in index]}}
    return ('<script type="application/ld+json">' + json.dumps(listing) + '</script>' +
            ''.join(e[1] for e in (cards if cards is not None else index)))


def search(rows, **overrides):
    args = dict(terms=[], device=None, route=None, page=1, limit=8)
    args.update(overrides)
    return catalog.lookup({"rows": rows}, SimpleNamespace(**args))


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.rows = catalog.parse_page(html([A, B, C]))

    def test_unknown_category_is_visible(self):
        self.assertEqual(search(self.rows, route="unknown")["items"][0]["id"], "new")
        self.assertEqual(search(self.rows, route="native")["matched_total"], 0)

    def test_explicit_future_native_route(self):
        future = html([C]).replace('data-method="plugin"', 'data-agent-route="native"')
        rows = catalog.parse_page(future)
        self.assertEqual(search(rows, device="note", route="native")["matched_total"], 1)
        wrong_model = catalog.parse_page(future.replace('data-devices="note"', 'data-devices="note4"'))
        self.assertEqual(search(wrong_model, route="native")["matched_total"], 0)
        unknown = catalog.parse_page(future.replace('data-agent-route="native"', 'data-agent-route="cloud-v2"'))
        self.assertEqual(search(unknown, route="unknown")["matched_total"], 1)

    def test_devices_and_pagination(self):
        self.assertEqual(search(self.rows, device="note")["matched_total"], 1)
        self.assertEqual(search(self.rows, device="note4c")["items"][0]["id"], "pet")
        result = search(self.rows, device="note4", page=2, limit=1)
        self.assertEqual(result["catalog_total"], 3)
        self.assertEqual(result["matched_total"], 2)
        self.assertFalse(result["has_more"])
        self.assertEqual(result["items"][0]["id"], "pet")

    def test_keyword_search(self):
        self.assertEqual(search(self.rows, terms=["日程", "日历"])["items"][0]["id"], "cloud")
        self.assertEqual(search(self.rows, terms=["词卡"])["matched_total"], 0)

    def test_incomplete_directory_rejected(self):
        with self.assertRaises(ValueError):
            catalog.parse_page(html([A, B], [A]))
        with self.assertRaises(ValueError):
            catalog.parse_page(html([A, A], [A]))

    def test_changed_fields_rejected(self):
        with self.assertRaises(ValueError):
            catalog.parse_page(html([A]).replace("project-summary", "missing"))

    def test_offline_and_network_error(self):
        with tempfile.TemporaryDirectory() as p, patch.dict(os.environ, {"XDG_CACHE_HOME": p}):
            with patch.object(catalog, "urlopen", side_effect=OSError("network")):
                args = SimpleNamespace(offline=False, refresh=True)
                with self.assertRaises(ValueError):
                    catalog.query_source(args)
                data = {"format": catalog.FORMAT, "source": catalog.SOURCE, "rows": self.rows,
                        "fetched_at": "2025-01-01T00:00:00+00:00"}
                catalog.write_cache(catalog.cache_path(), data)
                fallback, state, _ = catalog.query_source(args)
                self.assertEqual(state, "fallback_cache")
                self.assertEqual(fallback["fetched_at"], data["fetched_at"])
                args.offline = True
                self.assertEqual(catalog.query_source(args)[1], "offline_cache")


if __name__ == "__main__":
    unittest.main()

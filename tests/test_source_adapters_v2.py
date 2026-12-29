import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import refresh_events_v2 as v2


class SourceAdaptersV2Tests(unittest.TestCase):
    def test_generic_detail_parser_without_jsonld(self):
        html = """
        <html><body>
          <h1>St. Tammany Parish Fair</h1>
          <p>September 30, 2026 - October 4, 2026</p>
          <p>Location: St. Tammany Parish Fairgrounds</p>
          <p>1301 N Columbia St, Covington, LA 70433</p>
          <p>Outdoor fair with carnival rides, rodeo, livestock and live entertainment.</p>
        </body></html>
        """
        event = v2.parse_generic_event_detail(html, "https://example.com/event/fair/")
        self.assertIsNotNone(event)
        self.assertEqual(event["name"], "St. Tammany Parish Fair")
        self.assertEqual(event["startDate"], "2026-09-30")
        self.assertEqual(event["endDate"], "2026-10-04")
        self.assertEqual(event["location"]["address"]["addressRegion"], "LA")

    def test_nested_calendar_index_is_not_event_detail(self):
        source = {"detail_path_tokens": ["/events/", "/event/"]}
        for path in ("/holiday/events/", "/holiday/events?date=2026-12-10",
                     "/discover-downtown/events/", "/events/"):
            with self.subTest(path=path):
                self.assertFalse(v2.is_event_detail_url("https://example.com" + path, source))
        self.assertTrue(v2.is_event_detail_url(
            "https://example.com/discover-downtown/events/winter-fair/", source))

    def test_calendar_search_window_is_not_event_duration(self):
        # Minimal reproduction of Coastal Mississippi's actual landing page.
        html = """
        <h1>Find your holiday memories</h1>
        <p>Holiday festivals, outdoor celebrations and golf.</p>
        <p>Your search results for events starting from</p>
        <p>December 10, 2026 to December 10, 2027</p>
        <p>Location: Biloxi Visitor Center</p>
        <footer>PO Box 8005 | Biloxi, MS 39535</footer>
        """
        for path in ("/holiday/events/", "/events/holiday-guide/"):
            with self.subTest(path=path):
                self.assertIsNone(v2.parse_generic_event_detail(html, "https://example.com" + path))

    def test_generic_detail_rejects_footer_only_location(self):
        html = """
        <h1>Winter golf festival</h1>
        <p>December 30, 2026</p>
        <p>Outdoor festival</p>
        <footer>247 Florida St, Baton Rouge, LA 70801</footer>
        """
        self.assertIsNone(v2.parse_generic_event_detail(html, "https://example.com/events/winter/"))

    def test_tangipahoa_static_page_parser(self):
        html = """
        <html><body>
          <h2>SEPTEMBER 30 - OCTOBER 4, 2026</h2>
          <h3>Tangipahoa Parish Fair</h3>
          <p>400 Reid Ave, Amite, LA 70422</p>
          <p>Annual outdoor parish fair with carnival rides and livestock.</p>
        </body></html>
        """
        rows = v2.parse_tangipahoa_fairs(html, {"url": "https://example.com/fairs"})
        self.assertTrue(rows)
        self.assertEqual(rows[0]["name"], "Tangipahoa Parish Fair")
        self.assertEqual(rows[0]["startDate"], "2026-09-30")
        self.assertEqual(rows[0]["endDate"], "2026-10-04")

    def test_mardi_gras_schedule_parser(self):
        html = """
        <html><body>
          <div>Saturday Jan 30 2027</div>
          <div>Covington</div>
          <div>Krewe of Olympia 6:00pm view map</div>
          <div>Slidell</div>
          <div>Krewe of Bilge 12:00pm view map</div>
        </body></html>
        """
        rows = v2.parse_mardi_gras(html, {"url": "https://example.com/parades"})
        names = {r["name"] for r in rows}
        self.assertIn("Krewe of Olympia", names)
        self.assertIn("Krewe of Bilge", names)
        self.assertEqual(len(rows), 2)

    def test_lsu_home_schedule_parser(self):
        html = """
        <html><body>
          <div>SatOct 3</div>
          <div>vs.</div>
          <div>SatOct 3</div>
          <div>vs.McNeese</div>
          <div>Baton Rouge, La. (Tiger Stadium)</div>
          <div>6:45 PM CT</div>
        </body></html>
        """
        rows = v2.parse_lsu_football(html, {
            "url": "https://lsusports.net/sports/fb/schedule",
            "season": 2026,
        })
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "LSU Football vs McNeese")
        self.assertTrue(rows[0]["startDate"].startswith("2026-10-03T18:45"))

    def test_reinterpret_jsonld_times_as_local_wall_clock(self):
        event = {
            "startDate": "2026-10-03T08:00:00Z",
            "endDate": "2026-10-03T12:00:00Z",
        }
        fixed = v2.reinterpret_jsonld_times_as_local_wall_clock(event)
        self.assertEqual(fixed["startDate"], "2026-10-03T08:00:00-05:00")
        self.assertEqual(fixed["endDate"], "2026-10-03T12:00:00-05:00")

    def test_sitemap_url_extraction(self):
        xml = """<?xml version="1.0"?>
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <url><loc>https://example.com/event/a/</loc></url>
          <url><loc>https://example.com/event/b/</loc></url>
        </urlset>"""
        pages, maps = v2._sitemap_urls(xml)
        self.assertEqual(len(pages), 2)
        self.assertEqual(maps, [])


if __name__ == "__main__":
    unittest.main()

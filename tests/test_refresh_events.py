import json
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("refresh_events", ROOT / "scripts" / "refresh_events.py")
mod = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
sys.modules["refresh_events"] = mod
SPEC.loader.exec_module(mod)

class PipelineTests(unittest.TestCase):
    def test_reversed_source_dates_are_rejected(self):
        source = {"key": "test", "name": "Test", "url": "https://example.com"}
        event = mod.normalize_schema_event({
            "name": "Outdoor Festival", "startDate": "2026-10-04",
            "endDate": "2026-10-03",
        }, source)
        self.assertIsNone(event)

    def test_reversed_dates_do_not_overlap_window(self):
        from datetime import date
        event = {"start": "2026-10-04", "end": "2026-10-03"}
        self.assertFalse(mod.in_window(event, date(2026, 10, 3), date(2026, 10, 10)))

    def test_failed_source_retains_last_known_good_event(self):
        from datetime import date
        previous = [{
            "id": "lsu-test",
            "name": "LSU Football vs Test",
            "dates": ["2026-10-10"],
            "start": "2026-10-10T18:00:00-05:00",
            "end": None,
            "all_day": False,
            "latitude": 30.412,
            "longitude": -91.1838,
            "venue": "Tiger Stadium",
            "address": "Baton Rouge, LA",
            "city": "Baton Rouge",
            "state": "LA",
            "parish_county": "East Baton Rouge Parish",
            "idss_area": "Baton Rouge Metro",
            "category": "sports",
            "outdoor_status": "outdoor",
            "origin": "automated",
            "importance": "major",
            "location_confidence": 0.99,
            "outdoor_confidence": 0.99,
            "weather_exposure_notes": "",
            "source_name": "LSU Athletics",
            "source_url": "https://example.com/lsu",
        }]
        original_load_json = mod.load_json
        try:
            def fake_load_json(path, default):
                if path == mod.OUTPUT_EVENTS:
                    return previous
                return original_load_json(path, default)
            mod.load_json = fake_load_json
            accepted = []
            results = [mod.SourceResult(
                key="lsu_football", name="LSU Athletics", success=False,
                error="temporary source failure"
            )]
            retained = mod.retain_failed_source_events(
                accepted, results, date(2026, 10, 3), date(2026, 10, 10)
            )
        finally:
            mod.load_json = original_load_json
        self.assertEqual(retained, 1)
        self.assertEqual(len(accepted), 1)
        self.assertEqual(accepted[0]["name"], "LSU Football vs Test")

    def test_failed_enhanced_source_does_not_retain_calendar_index(self):
        from datetime import date
        from unittest.mock import patch
        previous = [
            {"id": "false-calendar", "name": "Find your holiday memories",
             "dates": ["2026-12-29"], "source_name": "Coastal Mississippi",
             "source_url": "https://www.coastalmississippi.com/holiday/events/"},
            {"id": "real-event", "name": "Actual Winter Fair",
             "dates": ["2026-12-29"], "source_name": "Coastal Mississippi",
             "source_url": "https://www.coastalmississippi.com/events/winter-fair/",
             "latitude": 30.4, "longitude": -88.9},
        ]
        original = mod.load_json
        with patch.object(mod, "load_json", side_effect=lambda path, default:
                          previous if path == mod.OUTPUT_EVENTS else original(path, default)):
            accepted = []
            mod.retain_failed_source_events(
                accepted, [mod.SourceResult("coastal_mississippi", "Coastal Mississippi", False)],
                date(2026, 12, 29), date(2027, 1, 5))
        self.assertEqual([x["id"] for x in accepted], ["real-event"])

    def test_valid_multiday_event_keeps_dates(self):
        event = mod.finalize({
            "name": "Outdoor Festival", "start": "2026-10-03", "end": "2026-10-04",
            "latitude": 30.0, "longitude": -90.0,
        })
        self.assertEqual(event["dates"], ["2026-10-03", "2026-10-04"])

    def test_long_event_dates_are_clipped_to_display_window_with_stable_id(self):
        from datetime import date
        source = {"name": "Outdoor Festival", "start": "2026-11-27",
                  "end": "2027-01-01", "all_day": True,
                  "latitude": 30.0, "longitude": -90.0}
        a = mod.finalize(dict(source), date(2026, 12, 28), date(2027, 1, 4))
        b = mod.finalize(dict(source), date(2026, 12, 29), date(2027, 1, 5))
        self.assertEqual(a["dates"], ["2026-12-28", "2026-12-29", "2026-12-30",
                                     "2026-12-31", "2027-01-01"])
        self.assertEqual(b["dates"], a["dates"][1:])
        self.assertEqual(a["id"], b["id"])

    def test_manual_series_correction_replaces_coarse_record_not_other_years(self):
        from datetime import date
        broad = {"name": "Celebration in the Oaks", "start": "2026-11-27",
                 "end": "2027-01-01", "latitude": 29.9934, "longitude": -90.0982,
                 "source_url": "https://test.example/cito", "dates": ["2026-12-31"]}
        later = dict(broad, start="2027-11-27")
        manual = dict(broad, start="2026-12-29T18:00:00-06:00",
                      end="2026-12-29T22:00:00-06:00", dates=["2026-12-29"],
                      replaces_automated={"source_url": broad["source_url"],
                                          "start_date": "2026-11-27"})
        merged = mod.merge_events([broad, later], [manual])
        self.assertEqual(len(merged), 2)
        self.assertNotIn(broad, merged)
        self.assertIn(later, merged)
        self.assertEqual([e["dates"] for e in merged if e.get("origin") == "manual"],
                         [["2026-12-29"]])
        self.assertTrue(all("replaces_automated" not in e for e in merged))

    def test_midnight_timed_event_dates_do_not_add_next_morning(self):
        from datetime import date
        event = mod.finalize({"name": "Concert", "start": "2026-12-31T21:00:00-06:00",
                              "end": "2027-01-01T00:00:00-06:00",
                              "latitude": 30, "longitude": -90},
                             date(2026, 12, 28), date(2027, 1, 4))
        self.assertEqual(event["dates"], ["2026-12-31"])

    def test_manual_holiday_records_exact_days_and_midnight(self):
        from datetime import date
        events = mod.manual_in_window(date(2026, 12, 29), date(2027, 1, 5),
                                      mod.load_json(mod.BOUNDARY_CACHE, {}))
        park = [e for e in events if e["name"] == "Celebration in the Oaks"]
        self.assertEqual(sorted(d for e in park for d in e["dates"]),
                         ["2026-12-29", "2026-12-30", "2027-01-01"])
        self.assertEqual([e["start"] for e in park if "2027-01-01" in e["dates"]],
                         ["2027-01-01T17:00:00-06:00"])
        nye = [e for e in events if e["name"] == "New Orleans Eve Concert"]
        self.assertEqual(len(nye), 1)
        self.assertEqual(nye[0]["end"], "2027-01-01T00:00:00-06:00")
        fireworks = [e for e in events if e["name"] == "New Orleans Eve Midnight Fireworks"]
        self.assertEqual(len(fireworks), 1)
        self.assertEqual(fireworks[0]["start"], "2027-01-01T00:00:00-06:00")
        self.assertIsNone(fireworks[0]["end"])

    def test_extract_jsonld_event(self):
        text = """<html><script type="application/ld+json">
        {"@context":"https://schema.org","@type":"Event","name":"Test Fest","startDate":"2026-09-26T12:00:00-05:00"}
        </script></html>"""
        events = mod.extract_jsonld_events(text)
        self.assertEqual(events[0]["name"], "Test Fest")

    def test_point_in_polygon(self):
        polygon = [[[-91, 29], [-89, 29], [-89, 31], [-91, 31], [-91, 29]]]
        self.assertTrue(mod.point_in_polygon(-90, 30, polygon))
        self.assertFalse(mod.point_in_polygon(-92, 30, polygon))

    def test_outdoor_relevance(self):
        event = {"name":"Riverfront Music Festival","description":"Outdoor festival with live music","venue":"City Park"}
        mod.classify_event(event)
        self.assertEqual(event["category"], "festival")
        self.assertEqual(event["outdoor_status"], "outdoor")
        self.assertTrue(mod.is_idss_relevant(event))

    def test_indoor_low_value_excluded(self):
        event = {"name":"Painting Workshop","description":"Indoor class at the museum","venue":"Museum Gallery"}
        mod.classify_event(event)
        self.assertFalse(mod.is_idss_relevant(event))

    def test_parking_does_not_count_as_park(self):
        event = {
            "name":"Craftin Cajuns Craft Show & Marketplace",
            "description":"This indoor shopping event has free admission and free parking.",
            "venue":"Civic Center"
        }
        mod.classify_event(event)
        self.assertEqual(event["outdoor_status"], "unknown")
        self.assertFalse(mod.is_idss_relevant(event))

    def test_houma_html_fallback(self):
        text = """<html><body>
        <h1>Hero Fest</h1>
        <div>SEPTEMBER 18–20, 2026</div>
        <p>Outdoor and indoor venues with live music, rides, food, and a 5K run.</p>
        <h3>calendar_month DATE</h3>
        <div>September 18–20, 2026</div>
        <h3>location_on LOCATION</h3>
        <div>Barry P. Bonvillain Civic Center</div>
        <div>346 Civic Center Blvd</div>
        <div>Houma, LA</div>
        <div>70360</div>
        <h3>attach_money PRICE</h3>
        </body></html>"""
        event = mod.parse_houma_event(text, "https://explorehouma.com/events/hero-fest/")
        self.assertIsNotNone(event)
        self.assertEqual(event["name"], "Hero Fest")
        self.assertEqual(event["startDate"][:10], "2026-09-18")
        self.assertEqual(event["endDate"][:10], "2026-09-20")
        self.assertEqual(event["location"]["name"], "Barry P. Bonvillain Civic Center")

    def test_houma_single_day_time_range(self):
        text = """<html><body>
        <h1>Maw Maw Walker</h1>
        <div>Saturday, October 3, 2026</div>
        <h3>calendar_month DATE</h3>
        <div>Saturday, October 3, 2026</div>
        <div>9:00AM-12:00PM</div>
        <h3>location_on LOCATION</h3>
        <div>Courthouse Square in Downtown Houma</div>
        <div>7856 Main Street</div>
        <div>Houma, LA 70360</div>
        <h3>attach_money PRICE</h3>
        </body></html>"""
        event = mod.parse_houma_event(text, "https://explorehouma.com/events/maw-maw-walker/")
        self.assertIsNotNone(event)
        self.assertEqual(event["startDate"], "2026-10-03T09:00:00-05:00")
        self.assertEqual(event["endDate"], "2026-10-03T12:00:00-05:00")

    def test_sidearm_text_home_football_parser(self):
        text = """<table>
        <tr><th>Date</th><th>Time</th><th>At</th><th>Opponent</th><th>Location</th></tr>
        <tr><td>Sep 26 (Sat)</td><td>6 p.m.</td><td>Home</td><td>Southern Miss (Hall of Fame)</td><td>NEW ORLEANS (Yulman Stadium)</td></tr>
        <tr><td>Oct 10 (Sat)</td><td>11:00 AM</td><td>Away</td><td>Army</td><td>West Point, NY</td></tr>
        </table>"""
        source = {
            "name":"Tulane Athletics",
            "url":"https://tulanegreenwave.com/sports/football/schedule/text",
            "season":2026, "team_name":"Tulane", "home_venue":"Yulman Stadium",
            "home_city":"New Orleans", "home_state":"LA"
        }
        events = mod.parse_sidearm_text_football(text, source)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["name"], "Tulane Football vs. Southern Miss")
        self.assertTrue(events[0]["startDate"].startswith("2026-09-26T18:00"))

    def test_sidearm_home_football_parser(self):
        text = """<ul>
        <li class="sidearm-schedule-game sidearm-schedule-home-game">
          <span>Sep 26 (Sat)</span><span>6 p.m.</span>
          <span>vs</span><span>Southern Miss</span>
          <span>NEW ORLEANS (Yulman Stadium)</span>
        </li>
        <li class="sidearm-schedule-game sidearm-schedule-away-game">
          <span>Oct 10 (Sat)</span><span>11:00 AM</span>
          <span>at</span><span>Army</span><span>West Point, NY</span>
        </li>
        </ul>"""
        source = {
            "name":"Tulane Athletics",
            "url":"https://tulanegreenwave.com/sports/football/schedule",
            "season":2026, "team_name":"Tulane", "home_venue":"Yulman Stadium",
            "home_city":"New Orleans", "home_state":"LA"
        }
        events = mod.parse_sidearm_football(text, source)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["name"], "Tulane Football vs. Southern Miss")
        self.assertTrue(events[0]["startDate"].startswith("2026-09-26T18:00"))

    def test_official_football_forces_sports_category(self):
        event = {
            "name": "Nicholls State University Vs Lamar",
            "description": "",
            "venue": "John L. Guidry Stadium",
            "_source_key": "nicholls_football",
            "_venue_outdoor_status": "outdoor",
            "_venue_importance": "major",
        }
        mod.classify_event(event)
        self.assertEqual(event["category"], "sports")
        self.assertTrue(mod.is_idss_relevant(event))

    def test_operational_context_from_city(self):
        event = {"city": "Thibodaux", "state": "LA", "latitude": 29.7958, "longitude": -90.802}
        mod.derive_operational_context(event)
        self.assertEqual(event["parish_county"], "Lafourche Parish")
        self.assertEqual(event["idss_area"], "Bayou Parishes")

    def test_evvnt_event_to_schema(self):
        source = {
            "name": "Sun Herald Events",
            "calendar_url": "https://www.sunherald.com/events/#/",
            "publisher_id": 12345,
        }
        raw = {
            "objectID": "abc123",
            "title": "Gulf Coast Outdoor Festival",
            "start_time": "2026-09-26T17:00:00-05:00",
            "end_time": "2026-09-26T21:00:00-05:00",
            "summary": "Outdoor festival with live music.",
            "venue": {
                "name": "Jones Park",
                "address_1": "2250 Jones Park Dr",
                "town": "Gulfport",
                "region": "MS",
                "postcode": "39501",
                "latitude": 30.367,
                "longitude": -89.094,
            },
            "source_broadcast_url": "https://example.com/event/abc123",
        }
        event = mod.evvnt_event_to_schema(raw, source)
        self.assertIsNotNone(event)
        self.assertEqual(event["name"], "Gulf Coast Outdoor Festival")
        self.assertEqual(event["location"]["name"], "Jones Park")
        self.assertEqual(event["location"]["address"]["addressLocality"], "Gulfport")
        self.assertEqual(event["location"]["geo"]["latitude"], 30.367)
        self.assertEqual(event["url"], "https://example.com/event/abc123")

    def test_cityspark_widget_payload_and_schema(self):
        outer = {
            "Content": (
                '<script>window.csCard("#x", '
                '{"Event":{"PId":19440135,"Name":"SL Championship Series",'
                '"Description":"Outdoor baseball championship game.",'
                '"Venue":"Keesler Federal Park","CityState":"Biloxi, MS",'
                '"DateStart":"2026-09-20T18:35:00Z","DateEnd":null,'
                '"AllDay":false,"HasTime":true,"longitude":-88.8926117,'
                '"latitude":30.3949046,"Address":"105 Caillavet St",'
                '"Zip":"39530"},"Slug":"SunHerald","allowUserSubmission":true});</script>'
            )
        }
        card = mod.parse_cityspark_widget_payload(json.dumps(outer))
        self.assertIsNotNone(card)
        event = mod.cityspark_card_to_schema(
            card,
            "2026-09-20T18",
            "https://www.sunherald.com/events/#/details/test/19440135/2026-09-20T18",
        )
        self.assertEqual(event["name"], "SL Championship Series")
        self.assertEqual(event["location"]["name"], "Keesler Federal Park")
        self.assertEqual(event["location"]["address"]["addressLocality"], "Biloxi")
        self.assertEqual(event["location"]["address"]["addressRegion"], "MS")
        self.assertAlmostEqual(event["location"]["geo"]["latitude"], 30.3949046)
        self.assertIn("18:35:00", event["startDate"])

    def test_cityspark_jsonp_wrapper_is_accepted(self):
        outer = {
            "Content": (
                '<script>window.csCard("#x", '
                '{"Event":{"Name":"Test Event","Venue":"Test Park"},'
                '"Slug":"SunHerald","allowUserSubmission":true});</script>'
            )
        }
        wrapped = "/**/ typeof cb === 'function' && cb(" + json.dumps(outer) + ");"
        card = mod.parse_cityspark_widget_payload(wrapped)
        self.assertIsNotNone(card)
        self.assertEqual(card["Event"]["Name"], "Test Event")

    def test_indoor_exhibit_walk_word_does_not_imply_outdoor_race(self):
        event = {
            "name": "Jurassic Quest",
            "description": "Walk among giant dinosaurs in an immersive exhibit.",
            "venue": "Mississippi Coast Convention Center",
            "address": "2350 Beach Blvd, Biloxi, MS",
        }
        mod.classify_event(event)
        self.assertNotEqual(event["category"], "race_parade")
        self.assertEqual(event["outdoor_status"], "unknown")
        self.assertFalse(mod.is_idss_relevant(event))

    def test_cityspark_all_day_occurrence_uses_calendar_date(self):
        card = {
            "Event": {
                "Name": "Outdoor Festival",
                "Description": "Outdoor festival in a park.",
                "Venue": "Test Park",
                "CityState": "Biloxi, MS",
                "DateStart": "2026-09-26T00:00:00Z",
                "AllDay": True,
                "HasTime": False,
                "latitude": 30.4,
                "longitude": -88.9,
                "Address": "1 Main St",
                "Zip": "39530",
            }
        }
        event = mod.cityspark_card_to_schema(
            card,
            "2026-09-27T00",
            "https://www.sunherald.com/events/#/details/test/123/2026-09-27T00",
        )
        self.assertEqual(event["startDate"], "2026-09-27")

    def test_duplicate_requires_overlap_and_proximity(self):
        a = {"name":"BlackAmericana Fest", "dates":["2026-09-26"], "latitude":29.9693, "longitude":-90.0853}
        b = {"name":"BlackAmericana Fest Day 2", "dates":["2026-09-26"], "latitude":29.9694, "longitude":-90.0854}
        self.assertTrue(mod.is_duplicate(a, b))
        b["dates"] = ["2026-09-27"]
        self.assertFalse(mod.is_duplicate(a, b))

if __name__ == "__main__":
    unittest.main()

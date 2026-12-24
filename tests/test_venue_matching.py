"""Venue matching regressions. Run: python -m unittest discover -s tests."""
import unittest
from unittest.mock import Mock, patch

from scripts import refresh


class VenueMatchingTests(unittest.TestCase):
    def test_all_configured_venue_names_match_themselves(self):
        for venue in refresh.VENUES:
            with self.subTest(venue=venue["name"]):
                self.assertEqual(
                    refresh.match_venue(venue["name"], venue["city"]),
                    venue,
                )

    def test_known_aliases_and_complete_phrases(self):
        cases = (
            ("The Get Down Music Venue", "Portland", "The Get Down"),
            ("Get Down", "Portland", "The Get Down"),
            ("THE GET DOWN, 680 SE 6th Ave, Portland, OR", "Portland", "The Get Down"),
            ("McMenamins Crystal Ballroom", "Portland", "Crystal Ballroom"),
            ("Revolution Hall - Portland", "Portland", "Revolution Hall"),
            ("Midtown Music Hall", "Bend", "Midtown Ballroom / Domino Room"),
            ("Midtown Ballroom", "Bend", "Midtown Ballroom / Domino Room"),
            ("Domino Room, Bend, OR", "Bend", "Midtown Ballroom / Domino Room"),
            ("Volcanic Theatre, Bend", "Bend", "Volcanic Theatre Pub"),
            ("Cuthbert Amphitheater", "Eugene", "Cuthbert Amphitheater"),
        )
        for raw, city, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(refresh.match_venue(raw, city)["name"], expected)

    def test_unconfigured_and_ambiguous_venues_do_not_match(self):
        cases = (
            ("Showdown Saloon", "Portland"),
            ("The Showdown", "Portland"),
            ("The Downbeat Bar", "Portland"),
            ("TBC - Downtown Portland", "Portland"),
            ("Hilton Portland Downtown", "Portland"),
            ("The Get Downstairs", "Portland"),
            ("Down", "Portland"),
            ("The Get Down Music Venue", "Bend"),
            ("Wonder Ballroom / Crystal Ballroom", "Portland"),
            ("Midtown Conference Room", "Bend"),
            ("", "Portland"),
            (None, "Portland"),
        )
        for raw, city in cases:
            with self.subTest(raw=raw, city=city):
                self.assertIsNone(refresh.match_venue(raw, city))

    def test_portland_collector_keeps_only_the_real_get_down(self):
        def event(title, venue):
            return {"title": title, "startsAt": "2099-12-27T04:00:00Z",
                    "venue": venue, "category": "music", "status": "scheduled"}

        rows = [
            event("Night After Christmas", {"name": "Showdown Saloon"}),
            event("Casual Eddie", {"name": "Showdown Saloon"}),
            event("Damian Erskine", {"name": "The Downbeat Bar"}),
            event("Downtown show", {"name": "TBC - Downtown Portland"}),
            event("Dinner Detective", {"name": "Hilton Portland Downtown"}),
            event("The Motet", {"name": "The Get Down Music Venue"}),
            event("Another Get Down show", "The Get Down"),
            event("Crystal show", {"name": "McMenamins Crystal Ballroom"}),
        ]
        result = Mock()
        result.json.return_value = rows
        with patch.object(refresh, "events", []), patch.object(refresh, "statuses", []):
            with patch.object(refresh, "get", return_value=result):
                refresh.collect_portland()
            self.assertEqual([(e["title"], e["venue"]) for e in refresh.events],
                             [("The Motet", "The Get Down"),
                              ("Another Get Down show", "The Get Down"),
                              ("Crystal show", "Crystal Ballroom")])
            self.assertEqual(refresh.statuses,
                             [{"name": "Portland Has Things JSON", "ok": True, "count": 3}])


if __name__ == "__main__":
    unittest.main()

"""Olsen Run storefront calendar regression tests."""
import unittest
from unittest.mock import Mock, patch
from scripts import refresh

class OlsenRunTests(unittest.TestCase):
    def test_official_variants_keep_showtimes_but_not_seating_duplicates(self):
        def variant(time, available=True, date="THURSDAY - JANUARY 1st 2099"):
            # 1 January 2099 is Thursday.
            return {"option1": date, "option2": time, "available": available}
        p = {"title": "COMEDY NIGHT", "handle": "comedy-night",
             "vendor": "Olsen Run Comedy Club and Lounge", "tags": ["upcoming"],
             "variants": [variant("6PM - EARLY SHOW", False),
                          variant("6PM - EARLY SHOW", True),
                          variant("8:30PM - LATE SHOW", False),
                          variant("8:30PM - LATE SHOW", False),
                          variant("wrong time"), variant("7PM", date="MONDAY - JANUARY 1st 2099")]}
        # A product without the upcoming tag or without the exact venue vendor
        # is not a published venue event.
        gift = dict(p, title="Gift Card", handle="gift-card", tags=[])
        other = dict(p, handle="other", vendor="Another venue")
        response = Mock()
        response.json.return_value = {"products": [p, gift, other]}
        with patch.object(refresh, "get", return_value=response), patch.object(refresh, "events", []), patch.object(refresh, "statuses", []):
            refresh.collect_olsen_run()
            self.assertEqual(refresh.statuses, [{"name": refresh.OLSEN_SOURCE, "ok": True, "count": 2}])
            self.assertEqual([e["startsAt"] for e in refresh.events], ["2099-01-01T18:00:00-08:00", "2099-01-01T20:30:00-08:00"])
            self.assertEqual([e["status"] for e in refresh.events], ["scheduled", "sold out"])
            self.assertTrue(all(e["url"] == "https://olsenrun.com/products/comedy-night" for e in refresh.events))
            self.assertEqual(len({refresh.event_dedupe_key(e) for e in refresh.events}), 2)
            self.assertEqual(refresh.event_dedupe_key(refresh.events[0]), refresh.event_dedupe_key(dict(refresh.events[0])))

    def test_venue_aliases(self):
        for name in ("Olsen Run Comedy Club", "Olsen Run Comedy Club and Lounge", "Olsen Run Comedy Club & Lounge"):
            self.assertEqual(refresh.match_venue(name, "Eugene")["name"], refresh.OLSEN_VENUE)
            self.assertIsNone(refresh.match_venue(name, "Portland"))

if __name__ == "__main__":
    unittest.main()

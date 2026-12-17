import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
import update as u

NOW = datetime(2026, 12, 17, 18, 0, tzinfo=u.IST)


def ev(title, date="2026-12-19", url="https://luma.com/abc", source="Luma", **k):
    return u.event(title, k.pop("city", "Mumbai"), date, url, source, **k)


class Merge(unittest.TestCase):
    def run_merge(self, stored, found):
        return u.merge(stored, found, NOW)

    def test_new_then_unchanged(self):
        ev1, a, _, _ = self.run_merge([], [ev("Founders Mixer", start="17:00")])
        self.assertEqual(a, 1)
        _, a, c, _ = self.run_merge(ev1, [ev("Founders Mixer", start="17:00")])
        self.assertEqual((a, c), (0, 0))

    def test_moved_date_updates_same_url(self):
        s, *_ = self.run_merge([], [ev("Founders Mixer")])
        s, a, c, _ = self.run_merge(s, [ev("Founders Mixer", date="2026-12-21")])
        self.assertEqual((a, c, s[0]["date"], len(s)), (0, 1, "2026-12-21", 1))

    def test_aggregator_does_not_override_organiser(self):
        s, *_ = self.run_merge([], [ev("Founders Mixer", venue="DevX")])
        s, *_ = self.run_merge(s, [ev("Founders Mixer", url="https://allevents.in/x/1", source="AllEvents", venue="Wrong")])
        self.assertEqual((len(s), s[0]["venue"], s[0]["url"]), (1, "DevX", "https://luma.com/abc"))

    def test_numbered_events_stay_apart(self):
        s, *_ = self.run_merge([], [ev("Startup Pitch Circuit 9"), ev("Startup Pitch Circuit 10", url="https://luma.com/b")])
        self.assertEqual(len(s), 2)

    def test_longer_title_from_aggregator_is_the_same_event(self):
        s, *_ = self.run_merge([], [ev("Brand Builders + Founders Mixer", start="17:00"),
                                    ev("Brand Builders + Founders Mixer, by SuperStuff", url="https://allevents.in/x", source="AllEvents", start="17:30")])
        self.assertEqual([e["source"] for e in s], ["Luma"])

    def test_filters_and_pruning(self):
        s, *_ = self.run_merge([], [ev("Shubham Karoti"), ev("Dubai Property Expo for investors"), ev("Startup Meetup", date="2026-12-10")])
        self.assertEqual(s, [])


class Parse(unittest.TestCase):
    def test_luma(self):
        e = u.luma_event({"event": {"name": "AI  Demo Night", "start_at": "2026-12-17T12:30:00.000Z", "end_at": "2026-12-17T20:30:00.000Z",
            "url": "xyz", "geo_address_info": {"city": "Bengaluru", "sublocality": "HSR"}}, "ticket_info": {"is_free": True, "require_approval": True},
            "calendar": {"name": "Personal"}, "hosts": [{"name": "A"}], "guest_count": 4})
        self.assertEqual((e["city"], e["date"], e["start"], e["end"], e["access"], e["host"]), ("Bengaluru", "2026-12-17", "18:00", "02:00", "Needs approval", "A"))
        self.assertNotIn("endDate", e)

    def test_allevents_time_and_city(self):
        page = '''<li data-link="https://allevents.in/mumbai/founders/1"><div>Sat, 19 Dec, 2026 - 05:00 PM</div></li>
        <script type="application/ld+json">[{"@type":"Event","name":"Founders Mixer","startDate":"2026-12-19","endDate":"2026-12-19",
        "url":"https:\\/\\/allevents.in\\/mumbai\\/founders\\/1","location":{"name":"DevX","address":{"addressLocality":"Mumbai"}}}]</script>'''
        u.get = lambda url, tries=2: page
        e = u.allevents()[0]
        self.assertEqual((e["start"], e["venue"], e["city"]), ("17:00", "DevX", "Mumbai"))

    def test_eventbrite(self):
        u.get = lambda url, tries=2: '''<script>window.__SERVER_DATA__ = {"search_data":{"events":{"results":[{"name":"Startup Mixer","start_date":"2026-12-19",
        "start_time":"17:00","end_time":"20:00","url":"https://www.eventbrite.com/e/1?aff=x","primary_venue":{"name":"V","address":{"localized_area_display":"Mumbai, MH"}}}]}}};
        window.x={}</script>'''
        e = u.eventbrite()
        self.assertEqual({x["city"] for x in e}, {"Mumbai"})
        self.assertEqual(e[0]["url"], "https://www.eventbrite.com/e/1")


if __name__ == "__main__":
    unittest.main()

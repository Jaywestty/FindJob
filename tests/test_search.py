"""Search logic: boolean rendering, the 24-hour window guard, storing.

Network-free: a fake client stands in for the API, so the CLI's decisions
are tested without a server or a browser.
"""
import unittest
from datetime import date, datetime, timedelta, timezone

from job_agent import search

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)


class FakeClient:
    def __init__(self) -> None:
        self.created: list[dict] = []
        self.rescores = 0
        self._next_id = 100

    def create_job(self, payload):
        for job in self.created:  # the API is idempotent on the URL
            if job["url"] == payload["url"]:
                return dict(job)
        job = {"id": self._next_id, **payload}
        self._next_id += 1
        self.created.append(job)
        return dict(job)

    def rescore(self):
        self.rescores += 1
        return {"task": "rescore", "state": "running"}


def _found(url: str = "https://example.com/job/1", posted="2026-12-23T09:00:00+00:00"):
    return search.FoundJob(url=url, title="Backend Engineer", company="Acme",
                           posted_date=posted)


class TestBoolean(unittest.TestCase):
    def test_phrase_quotes_multiword_and_collapses_space(self):
        self.assertEqual(search.phrase("  Backend   Engineer "),
                         '"Backend Engineer"')
        self.assertEqual(search.phrase("python"), "python")

    def test_roles_are_ored(self):
        self.assertEqual(
            search.boolean_query(["Backend Engineer", "Python Developer"]),
            '("Backend Engineer" OR "Python Developer")')

    def test_must_have_and_exclude_on_linkedin(self):
        self.assertEqual(
            search.boolean_query(["Backend Engineer"], ["remote", "Lagos"],
                                 ["intern", "senior staff"]),
            '"Backend Engineer" (remote OR Lagos) '
            'NOT (intern OR "senior staff")')

    def test_x_and_google_exclude_with_minus(self):
        self.assertEqual(
            search.boolean_query(["backend"], exclude=["intern", "senior staff"],
                                 platform="x"),
            'backend -intern -"senior staff"')

    def test_empty_parts_are_omitted(self):
        self.assertEqual(search.boolean_query([]), "")
        self.assertEqual(search.boolean_query(["dev"], [], []), "dev")


class TestPlan(unittest.TestCase):
    def test_default_platforms_and_urls(self):
        plan = search.search_plan(["Backend Engineer"],
                                  location="Lagos, Nigeria",
                                  today=date(2026, 12, 23))
        self.assertEqual([q.platform for q in plan], ["linkedin", "x"])
        linkedin, x = plan
        self.assertIn("f_TPR=r86400", linkedin.url)  # past 24 hours
        self.assertIn("Lagos", linkedin.url)
        self.assertIn("since%3A2026-12-22", x.url)  # yesterday, day granularity
        self.assertEqual(x.window_hours, 24)

    def test_platform_override_and_google(self):
        plan = search.search_plan(["dev"], platforms=["google"])
        self.assertEqual([q.platform for q in plan], ["google"])
        self.assertIn("qdr%3Ad", plan[0].url)  # past day

    def test_unknown_platform_raises(self):
        with self.assertRaises(ValueError):
            search.search_plan(["dev"], platforms=["myspace"])

    def test_remote_filter(self):
        plan = search.search_plan(["dev"], section={"remote": True},
                                  platforms=["linkedin"])
        self.assertIn("f_WT=2", plan[0].url)

    def test_x_home_sweep(self):
        plan = search.search_plan(["dev"], section={"x_home": True},
                                  platforms=["x"])
        self.assertEqual([q.platform for q in plan], ["x", "x_home"])
        self.assertEqual(plan[1].url, "https://x.com/home")

    def test_linkedin_searches_every_location_home_first(self):
        plan = search.search_plan(
            ["dev"], location="Lagos, Nigeria",
            section={"locations": ["European Union", "APAC"]},
            platforms=["linkedin"])
        self.assertEqual([q.location for q in plan],
                         ["Lagos, Nigeria", "European Union", "APAC"])
        for q in plan:
            self.assertIn("f_TPR=r86400", q.url)
        self.assertIn("European+Union", plan[1].url)

    def test_locations_are_deduped_against_home(self):
        plan = search.search_plan(
            ["dev"], location="Lagos, Nigeria",
            section={"locations": ["lagos, nigeria", "Africa"]},
            platforms=["linkedin"])
        self.assertEqual([q.location for q in plan],
                         ["Lagos, Nigeria", "Africa"])

    def test_location_accepts_a_plain_string(self):
        plan = search.search_plan(["dev"], section={"locations": "APAC"},
                                  platforms=["linkedin"])
        self.assertEqual([q.location for q in plan], ["APAC"])

    def test_no_location_means_one_unfiltered_search(self):
        plan = search.search_plan(["dev"], platforms=["linkedin"])
        self.assertEqual([q.location for q in plan], [""])
        self.assertNotIn("location=", plan[0].url)

    def test_x_is_one_search_regardless_of_locations(self):
        plan = search.search_plan(
            ["dev"], section={"locations": ["APAC"]}, platforms=["x"])
        self.assertEqual([q.platform for q in plan], ["x"])

    def test_window_is_configurable_and_in_the_dict(self):
        plan = search.search_plan(["dev"], section={"window_hours": 12},
                                  platforms=["linkedin"])
        self.assertEqual(plan[0].window_hours, 12)
        self.assertEqual(plan[0].to_dict()["window_hours"], 12)

    def test_boolean_config_reaches_the_query(self):
        plan = search.search_plan(
            ["dev"], section={"boolean": {"must_have": ["remote"],
                                          "exclude": ["intern"]}},
            platforms=["linkedin"])
        self.assertIn("remote", plan[0].query)
        self.assertIn("NOT intern", plan[0].query)


class TestWindow(unittest.TestCase):
    def test_iso_datetimes(self):
        self.assertTrue(search.within_window(
            "2026-12-23T09:00:00+00:00", now=NOW))
        self.assertTrue(search.within_window(
            "2026-12-22T13:00:00+00:00", now=NOW))  # 23h
        self.assertFalse(search.within_window(
            "2026-12-22T11:00:00+00:00", now=NOW))  # 25h

    def test_relative_labels(self):
        self.assertTrue(search.within_window("3 hours ago", now=NOW))
        self.assertFalse(search.within_window("2 days ago", now=NOW))
        self.assertTrue(search.within_window("yesterday", now=NOW))

    def test_date_only_counts_from_midnight(self):
        self.assertTrue(search.within_window("2026-12-23", now=NOW))
        self.assertFalse(search.within_window("2026-12-22", now=NOW))

    def test_future_timestamp_is_fresh(self):
        self.assertTrue(search.within_window(
            "2026-12-23T15:00:00+00:00", now=NOW))

    def test_missing_or_unreadable_is_not_fresh(self):
        for value in (None, "", "recently", "not a date"):
            self.assertFalse(search.within_window(value, now=NOW))

    def test_window_hours_is_honoured(self):
        self.assertFalse(search.within_window(
            "2026-12-23T03:00:00+00:00", now=NOW, window_hours=6))


class TestFoundJob(unittest.TestCase):
    def test_from_dict_maps_fields(self):
        item = search.FoundJob.from_dict(
            {"url": " https://x.co/1 ", "title": "Dev", "posted_date": "",
             "platform": "x"})
        self.assertEqual(item.url, "https://x.co/1")
        self.assertEqual(item.title, "Dev")
        self.assertIsNone(item.posted_date)
        self.assertEqual(item.platform, "x")

    def test_url_is_required(self):
        with self.assertRaises(ValueError):
            search.FoundJob.from_dict({"title": "no link"})


class TestStore(unittest.TestCase):
    def test_fresh_job_is_stored_and_rescored_once(self):
        client = FakeClient()
        report = search.store_found(client, [_found(), _found("https://x.co/2")],
                                    now=NOW)
        self.assertEqual(report["stored"], 2)
        self.assertEqual(report["rejected"], 0)
        self.assertTrue(report["rescored"])
        self.assertEqual(client.rescores, 1)

    def test_stale_and_undated_are_rejected(self):
        client = FakeClient()
        report = search.store_found(
            client, [_found(posted="2026-12-21T09:00:00+00:00"),
                     _found("https://x.co/2", posted=None)], now=NOW)
        self.assertEqual(report["rejected"], 2)
        self.assertEqual(client.created, [])
        self.assertEqual("no readable posting date",
                         report["results"][1]["reason"])
        self.assertFalse(report["rescored"])

    def test_force_stores_outside_the_window(self):
        client = FakeClient()
        report = search.store_found(
            client, [_found(posted="2026-12-20")], now=NOW, force=True)
        self.assertEqual(report["stored"], 1)

    def test_same_url_twice_in_a_batch_is_a_duplicate(self):
        client = FakeClient()
        report = search.store_found(client, [_found(), _found()], now=NOW)
        self.assertEqual(report["stored"], 1)
        self.assertEqual(report["duplicate"], 1)
        self.assertEqual(report["results"][1]["status"], "duplicate")
        self.assertEqual(len(client.created), 1)

    def test_relative_label_is_normalized_before_storing(self):
        client = FakeClient()
        search.store_found(client, [_found(posted="3 hours ago")], now=NOW)
        self.assertEqual(client.created[0]["posted_date"],
                         (NOW - timedelta(hours=3)).isoformat())

    def test_no_rescore_when_disabled(self):
        client = FakeClient()
        search.store_found(client, [_found()], now=NOW, rescore=False)
        self.assertEqual(client.rescores, 0)


if __name__ == "__main__":
    unittest.main()

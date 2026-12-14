"""Portal detection: which board a URL belongs to and whether it needs a
login before the form."""
import unittest

from job_agent.apply.portal import (detect_platform, login_required,
                                    platform_info)


class TestDetect(unittest.TestCase):
    def test_known_hosts(self):
        cases = {
            "https://boards.greenhouse.io/acme/jobs/1": "greenhouse",
            "https://jobs.lever.co/acme": "lever",
            "https://jobs.ashbyhq.com/acme": "ashby",
            "https://apply.workable.com/acme": "workable",
            "https://acme.myworkdayjobs.com/en-US/careers": "workday",
            "https://www.linkedin.com/jobs/view/123": "linkedin",
            "https://ng.indeed.com/viewjob?jk=1": "indeed",
        }
        for url, expected in cases.items():
            self.assertEqual(detect_platform(url), expected, url)

    def test_unknown_is_generic(self):
        self.assertEqual(detect_platform("https://acme.com/careers"),
                         "generic")
        self.assertEqual(detect_platform(None), "generic")
        self.assertEqual(detect_platform(""), "generic")

    def test_case_insensitive(self):
        self.assertEqual(detect_platform("HTTPS://BOARDS.GREENHOUSE.IO/X"),
                         "greenhouse")

    def test_login_expectations(self):
        self.assertFalse(login_required("greenhouse"))
        self.assertFalse(login_required("lever"))
        self.assertTrue(login_required("workday"))
        self.assertTrue(login_required("linkedin"))
        self.assertFalse(login_required("generic"))

    def test_platform_info_falls_back(self):
        self.assertEqual(platform_info("nope")["label"], "Company site")
        self.assertEqual(platform_info("greenhouse")["label"], "Greenhouse")


if __name__ == "__main__":
    unittest.main()

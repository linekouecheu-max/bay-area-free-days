import datetime as dt
import unittest

import free_days as fd


def attraction(name, *rules, **extra):
    a = {"name": name, "city": "Testville", "url": "https://example.org", "rules": list(rules),
         "region": "East Bay"}
    a.update(extra)
    return a


class RuleTests(unittest.TestCase):
    def test_first_sunday(self):
        rule = {"type": "monthly_weekday", "nth": 1, "weekday": "sun"}
        self.assertTrue(fd.rule_matches(rule, dt.date(2027, 1, 3)))
        self.assertFalse(fd.rule_matches(rule, dt.date(2027, 1, 10)))

    def test_last_and_fifth_weekday(self):
        last_fri = {"type": "monthly_weekday", "nth": -1, "weekday": "fri"}
        self.assertTrue(fd.rule_matches(last_fri, dt.date(2027, 1, 29)))
        fifth_mon = {"type": "monthly_weekday", "nth": 5, "weekday": "mon"}
        self.assertFalse(any(fd.rule_matches(fifth_mon, dt.date(2027, 2, d)) for d in range(1, 29)))

    def test_weekly_dates_months_and_exceptions(self):
        self.assertTrue(fd.rule_matches({"type": "weekly", "weekday": "sat"}, dt.date(2027, 1, 2)))
        dates = {"type": "dates", "dates": ["2027-02-14"]}
        self.assertTrue(fd.rule_matches(dates, dt.date(2027, 2, 14)))
        self.assertFalse(fd.rule_matches(dates, dt.date(2027, 2, 15)))
        seasonal = {"type": "weekly", "weekday": "sat", "months": [6, 7, 8]}
        self.assertFalse(fd.rule_matches(seasonal, dt.date(2027, 1, 2)))
        skipped = {"type": "weekly", "weekday": "sat", "except_dates": ["2027-01-02"]}
        self.assertFalse(fd.rule_matches(skipped, dt.date(2027, 1, 2)))


class MessageTests(unittest.TestCase):
    def setUp(self):
        self.data = [
            attraction("Sunday Museum", {"type": "monthly_weekday", "nth": 1, "weekday": "sun",
                                         "who": "Bay Area residents"}),
            attraction("Always Farm", {"type": "always"}),
            attraction("Quiet Garden", {"type": "weekly", "weekday": "sun", "remind": False}),
        ]

    def test_reminder_only_day_before(self):
        self.assertIsNone(fd.build_reminder(self.data, dt.date(2027, 1, 1)))
        subject, text, html_body = fd.build_reminder(self.data, dt.date(2027, 1, 2))
        self.assertIn("Sunday Museum", subject)
        self.assertIn("Bay Area residents", html_body)
        self.assertNotIn("Always Farm", text)
        self.assertNotIn("Quiet Garden", text)

    def test_digest_covers_week_and_always_free(self):
        subject, text, _ = fd.build_digest(self.data, dt.date(2027, 1, 1))
        self.assertIn("Jan 1 to Jan 7", subject)
        self.assertIn("SUNDAY, JANUARY 3", text)
        self.assertLess(text.index("THIS WEEKEND"), text.index("ALWAYS FREE"))
        self.assertIn("Always Farm", text)
        self.assertIn("Quiet Garden", text)

    def test_discounts_and_kids_free(self):
        data = self.data + [attraction(
            "Paid Zoo",
            {"type": "weekly", "weekday": "wed", "deal": "discount", "price": "$5 per person"},
            {"type": "always", "deal": "kids_free", "who": "kids 2 and under"},
            {"type": "always", "deal": "discount", "who": "EBT cardholders", "price": "$3"},
            regular_price="adult $25")]
        _, text, html_body = fd.build_digest(data, dt.date(2027, 1, 1))
        self.assertIn("DISCOUNT: $5 per person", text)
        self.assertIn("Kids 2 and under free; EBT cardholders: $3; Regular price: adult $25", text)
        self.assertNotIn("Paid Zoo", fd._text_list(fd.always_free(data)))
        subject, _, _ = fd.build_reminder(data, dt.date(2027, 1, 5))
        self.assertTrue(subject.startswith("Discount tomorrow: Paid Zoo"))

    def test_lead_days(self):
        subject, _, _ = fd.build_reminder(self.data, dt.date(2026, 12, 31), lead_days=3)
        self.assertEqual(subject, "Free on Sunday: Sunday Museum")

    def test_real_data_is_valid(self):
        attractions = fd.load_attractions()
        self.assertEqual(fd.validate(attractions), [])
        self.assertGreater(len(attractions), 0)


if __name__ == "__main__":
    unittest.main()

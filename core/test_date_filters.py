from datetime import date

from django.template import Context, Template
from django.test import SimpleTestCase


class DatePreferenceTemplateFilterTests(SimpleTestCase):
    def test_date_filter_supports_all_account_formats(self):
        template = Template("{% load date_tags %}{{ value|preference_date:format }}")
        value = date(2026, 12, 13)
        expected = {
            "MM/DD/YYYY": "12/13/2026",
            "DD/MM/YYYY": "13/12/2026",
            "YYYY-MM-DD": "2026-12-13",
        }
        for date_format, formatted in expected.items():
            with self.subTest(date_format=date_format):
                rendered = template.render(Context({"value": value, "format": date_format}))
                self.assertEqual(rendered, formatted)

    def test_date_filter_handles_iso_date_strings(self):
        template = Template("{% load date_tags %}{{ value|preference_date:format }}")
        rendered = template.render(Context({"value": "2026-12-13", "format": "DD/MM/YYYY"}))
        self.assertEqual(rendered, "13/12/2026")

    def test_date_filter_returns_empty_for_missing_values(self):
        template = Template("{% load date_tags %}{{ value|preference_date:format }}")
        rendered = template.render(Context({"value": None, "format": "MM/DD/YYYY"}))
        self.assertEqual(rendered, "")

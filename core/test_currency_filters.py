from decimal import Decimal

from django.template import Context, Template
from unittest.mock import patch

from django.test import SimpleTestCase


class CurrencyTemplateFilterTests(SimpleTestCase):
    def test_money_filter_uses_selected_currency_symbol(self):
        template = Template("{% load currency_tags %}{{ amount|money:currency }}")
        cases = (("PHP", "₱1,234.50"), ("USD", "$1,234.50"), ("EUR", "€1,234.50"))
        for currency, expected in cases:
            with self.subTest(currency=currency):
                with patch("core.templatetags.currency_tags.convert_amount", return_value=Decimal("1234.50")):
                    rendered = template.render(Context({"amount": Decimal("1234.5"), "currency": currency}))
                self.assertEqual(rendered, expected)

    def test_money_filter_formats_negative_amounts(self):
        template = Template("{% load currency_tags %}{{ amount|money:currency }}")
        rendered = template.render(Context({"amount": Decimal("-80.25"), "currency": "PHP"}))
        self.assertEqual(rendered, "-₱80.25")

    def test_money_filter_returns_empty_for_invalid_values(self):
        template = Template("{% load currency_tags %}{{ amount|money:currency }}")
        rendered = template.render(Context({"amount": "not-a-number", "currency": "PHP"}))
        self.assertEqual(rendered, "")

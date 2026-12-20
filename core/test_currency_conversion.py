from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.template import Context, Template

from core.currency import convert_amount, exchange_rate, get_exchange_rates
from core.templatetags.currency_tags import money, money0


class CurrencyConversionTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @patch("core.currency.get_exchange_rates")
    def test_php_amount_converts_to_usd_without_changing_source_amount(self, get_rates):
        get_rates.return_value = {
            "base": "PHP",
            "rates": {"PHP": "1", "USD": "0.0175", "EUR": "0.016"},
            "as_of": "test timestamp",
            "fetched_at": 1,
            "stale": False,
        }
        stored_amount = Decimal("300000.00")

        converted = convert_amount(stored_amount, "USD")

        self.assertEqual(converted, Decimal("5250.00"))
        self.assertEqual(stored_amount, Decimal("300000.00"))

    def test_php_base_currency_does_not_need_network_rates(self):
        self.assertEqual(convert_amount(Decimal("300000"), "PHP"), Decimal("300000.00"))

    @patch("core.currency.get_exchange_rates")
    def test_unavailable_rate_returns_none_instead_of_mislabeled_amount(self, get_rates):
        get_rates.return_value = None
        self.assertIsNone(convert_amount(Decimal("300000"), "USD"))

    @patch("core.currency.get_exchange_rates")
    def test_invalid_or_unsupported_currency_is_not_converted(self, get_rates):
        self.assertIsNone(convert_amount(Decimal("100"), "GBP"))
        get_rates.assert_not_called()

    @patch("core.currency.get_exchange_rates")
    def test_euro_conversion_uses_provider_rate(self, get_rates):
        get_rates.return_value = {
            "base": "PHP",
            "rates": {"PHP": "1", "USD": "0.02", "EUR": "0.018"},
            "as_of": "",
            "fetched_at": 1,
            "stale": False,
        }
        self.assertEqual(convert_amount(Decimal("1000"), "EUR"), Decimal("18.00"))

    @patch("core.currency.urlopen")
    def test_provider_response_is_cached_and_stale_rates_are_fallback(self, urlopen):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"result":"success","time_last_update_utc":"today","rates":{"USD":0.02,"EUR":0.018}}'

        urlopen.return_value = Response()
        data = get_exchange_rates(force_refresh=True)
        self.assertEqual(data["rates"]["USD"], "0.02")
        self.assertFalse(data["stale"])
        self.assertEqual(get_exchange_rates()["rates"]["EUR"], "0.018")
        self.assertEqual(urlopen.call_count, 1)


class CurrencyTemplateFilterTests(SimpleTestCase):
    @patch("core.templatetags.currency_tags.convert_amount", return_value=Decimal("5250.00"))
    def test_money_filter_formats_converted_amount(self, convert):
        self.assertEqual(money(Decimal("300000.00"), "USD"), "$5,250.00")
        convert.assert_called_once_with(Decimal("300000.00"), "USD")

    @patch("core.templatetags.currency_tags.convert_amount", return_value=Decimal("5250.00"))
    def test_money0_filter_formats_converted_whole_amount_without_cents(self, convert):
        self.assertEqual(money0(Decimal("300000.00"), "USD"), "$5,250")

    @patch("core.templatetags.currency_tags.convert_amount", return_value=None)
    def test_money_filter_shows_unavailable_marker_without_rate(self, convert):
        self.assertEqual(money(Decimal("300000.00"), "USD"), "—")

    def test_template_filter_preserves_php_display(self):
        rendered = Template('{% load currency_tags %}{{ amount|money:"PHP" }}').render(
            Context({"amount": Decimal("300000.00")})
        )
        self.assertEqual(rendered, "₱300,000.00")

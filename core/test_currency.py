import json
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from core.currency import CACHE_KEY, convert_amount, exchange_rate, get_exchange_rates
from core.templatetags.currency_tags import money, money0
from core.forms import ExpenseForm
from core.models import Expense, Property, UserPreference
from django.contrib.auth import get_user_model


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class CurrencyConversionTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_php_base_currency_does_not_require_provider(self):
        with patch("core.currency.urlopen") as open_url:
            self.assertEqual(convert_amount(Decimal("300000.00"), "PHP"), Decimal("300000.00"))
            open_url.assert_not_called()

    def test_converts_php_amount_using_provider_rate(self):
        payload = {
            "result": "success",
            "time_last_update_utc": "Mon, 21 Dec 2026 00:00:01 +0000",
            "rates": {"USD": 0.017, "EUR": 0.015},
        }
        response = patch("core.currency.urlopen")
        with response as open_url:
            open_url.return_value.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            self.assertEqual(convert_amount(Decimal("300000.00"), "USD"), Decimal("5100.00"))
            self.assertEqual(open_url.call_count, 1)

    def test_uses_cached_rate_without_repeated_provider_call(self):
        cache.set(CACHE_KEY, {
            "base": "PHP",
            "rates": {"PHP": "1", "USD": "0.02", "EUR": "0.018"},
            "as_of": "cached timestamp",
            "fetched_at": __import__("time").time(),
            "stale": False,
        }, 600)
        with patch("core.currency.urlopen") as open_url:
            self.assertEqual(convert_amount("300000", "USD"), Decimal("6000.00"))
            open_url.assert_not_called()

    def test_stale_rate_is_used_when_provider_is_unavailable(self):
        import time
        cache.set(CACHE_KEY, {
            "base": "PHP",
            "rates": {"PHP": "1", "USD": "0.02", "EUR": "0.018"},
            "as_of": "older timestamp",
            "fetched_at": time.time() - 7 * 60 * 60,
            "stale": False,
        }, 8 * 24 * 60 * 60)
        with patch("core.currency.urlopen", side_effect=OSError("offline")):
            rate, metadata = exchange_rate("USD")
        self.assertEqual(rate, Decimal("0.02"))
        self.assertTrue(metadata["stale"])

    def test_unavailable_rate_returns_none_instead_of_unconverted_amount(self):
        with patch("core.currency.urlopen", side_effect=OSError("offline")):
            self.assertIsNone(convert_amount("300000", "USD"))
            self.assertEqual(money("300000", "USD"), "—")

    def test_unsupported_currency_is_not_converted(self):
        self.assertIsNone(convert_amount("300000", "JPY"))

    def test_money_filters_convert_before_formatting(self):
        with patch("core.templatetags.currency_tags.convert_amount", return_value=Decimal("5100.00")):
            self.assertEqual(money("300000", "USD"), "$5,100.00")
        with patch("core.templatetags.currency_tags.convert_amount", return_value=Decimal("5100")):
            self.assertEqual(money0("300000", "USD"), "$5,100")


class CurrencyFormConversionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="currency-manager", password="safe-test-password")
        self.preference = UserPreference.objects.get(user=self.user)
        self.preference.currency = "USD"
        self.preference.save()
        self.property = Property.objects.create(owner=self.user, name="Currency House", address="1 Currency Road")

    @patch("core.forms.exchange_rate", return_value=(Decimal("0.017"), {"as_of": "test", "stale": False}))
    def test_new_expense_entered_in_usd_is_stored_as_php(self, _rate):
        form = ExpenseForm(data={
            "property": self.property.pk,
            "unit": "",
            "category": Expense.Category.MAINTENANCE,
            "expense_date": date.today().isoformat(),
            "amount": "5100.00",
            "notes": "",
        }, user=self.user)

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["amount"], Decimal("300000.00"))

    @patch("core.forms.exchange_rate", return_value=(Decimal("0.017"), {"as_of": "test", "stale": False}))
    def test_existing_php_expense_is_prefilled_in_usd_for_editing(self, _rate):
        expense = Expense.objects.create(
            property=self.property,
            category=Expense.Category.MAINTENANCE,
            expense_date=date.today(),
            amount=Decimal("300000.00"),
        )
        form = ExpenseForm(user=self.user, instance=expense)
        self.assertEqual(form["amount"].value(), Decimal("5100.00"))

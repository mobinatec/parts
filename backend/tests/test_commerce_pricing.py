import unittest
from datetime import datetime, timedelta
from app.commerce_pricing import PriceContext, PriceResolutionError, resolve_price_rule


class CommercePriceResolutionTests(unittest.TestCase):
    def setUp(self):
        self.context = PriceContext(
            part_id=10, buyer_segment="REPAIR_SHOP", buyer_organization_id=20,
            seller_organization_id=30, channel="B2B", sale_mode="WHOLESALE",
            quantity=12, currency="IRR", at=datetime(2027, 1, 1),
        )

    def rule(self, **overrides):
        row = {
            "id": 1, "price_list_id": 5, "price_list_version": 3,
            "part_id": 10, "buyer_segment": "ANY",
            "buyer_organization_id": None, "seller_organization_id": None,
            "channel": "ANY", "sale_mode": "ANY", "min_quantity": 1,
            "max_quantity": None, "unit_price_minor": 100000,
            "priority": 0, "currency": "IRR", "is_active": True,
            "effective_from": None, "effective_to": None,
        }
        row.update(overrides)
        return row

    def test_specific_repair_shop_contract_beats_general_list(self):
        general = self.rule(id=1, unit_price_minor=120000)
        contract = self.rule(
            id=2, buyer_organization_id=20, seller_organization_id=30,
            buyer_segment="REPAIR_SHOP", channel="B2B",
            sale_mode="WHOLESALE", min_quantity=10,
            unit_price_minor=90000, contract_reference="contract-42",
        )
        result = resolve_price_rule([general, contract], self.context)
        self.assertEqual(result["rule_id"], 2)
        self.assertEqual(result["unit_price_minor"], 90000)
        self.assertEqual(result["price_list_version"], 3)

    def test_ambiguous_equal_priority_rules_are_rejected(self):
        with self.assertRaisesRegex(PriceResolutionError, "Ambiguous"):
            resolve_price_rule([
                self.rule(id=7, unit_price_minor=100),
                self.rule(id=8, unit_price_minor=200),
            ], self.context)

    def test_quantity_tier_and_effective_window_are_enforced(self):
        expired = self.rule(id=1, min_quantity=10, effective_to=datetime(2026, 12, 31))
        below_minimum = self.rule(id=2, min_quantity=13)
        valid = self.rule(id=3, min_quantity=10, unit_price_minor=777)
        result = resolve_price_rule([expired, below_minimum, valid], self.context)
        self.assertEqual(result["rule_id"], 3)
        self.assertEqual(result["unit_price_minor"], 777)

    def test_currency_and_part_must_match(self):
        with self.assertRaises(PriceResolutionError):
            resolve_price_rule([self.rule(currency="USD")], self.context)
        with self.assertRaises(PriceResolutionError):
            resolve_price_rule([self.rule(part_id=11)], self.context)


if ( __name__ == "__main__" ):
    unittest.main()

"""Pure split math for the disabled-payment sandbox."""
import unittest

from collaboration_split import allocate_minor_units, equal_shares, settlement_preview


class AllocationTests(unittest.TestCase):
    def test_equal_split(self):
        self.assertEqual(equal_shares([4, 9]), {4: 5000, 9: 5000})
        self.assertEqual(allocate_minor_units(100000, {4: 5000, 9: 5000}),
                         {4: 50000, 9: 50000})

    def test_rounding_conserves_money_and_is_independent_of_dict_order(self):
        self.assertEqual(allocate_minor_units(101, {9: 5000, 4: 5000}), {4: 51, 9: 50})
        self.assertEqual(allocate_minor_units(101, {4: 5000, 9: 5000}), {4: 51, 9: 50})
        self.assertEqual(sum(allocate_minor_units(1, equal_shares([4, 9, 15])).values()), 1)

    def test_custom(self):
        self.assertEqual(allocate_minor_units(1000, {4: 7000, 9: 3000}), {4: 700, 9: 300})

    def test_model_a_net_and_rounding(self):
        quote = settlement_preview(gross_minor=10_000_000, refund_minor=500_000,
            fee_minor=200_000, expense_minor=3_000_000, reserve_minor=1_000_000,
            shares={4:6000,9:4000})
        self.assertEqual(quote["distributable_minor"], 5_300_000)
        self.assertEqual(quote["allocations"], {4:3_180_000,9:2_120_000})
        self.assertEqual(quote["platform_fee_minor"], 0)

    def test_model_a_shortfall_is_not_a_platform_debt(self):
        quote = settlement_preview(gross_minor=100, refund_minor=50,
            fee_minor=10, expense_minor=90, reserve_minor=20,
            shares={4:5000,9:5000})
        self.assertEqual(quote["shortfall_minor"], 70)
        self.assertEqual(quote["allocations"], {4:0,9:0})
        self.assertEqual(quote["beneficiary_funding_minor"], {4:35,9:35})
        self.assertEqual(quote["beneficiary_operating_loss_minor"], {4:25,9:25})
        self.assertEqual(quote["platform_funding_minor"], 0)

    def test_model_a_disputes_and_reserve(self):
        quote = settlement_preview(gross_minor=100, refund_minor=10,
            dispute_loss_minor=20, fee_minor=5, expense_minor=5,
            reserve_minor=70, shares={4:6000,9:4000})
        self.assertEqual(quote["operating_net_minor"],60)
        self.assertEqual(quote["shortfall_minor"],10)
        self.assertEqual(quote["beneficiary_funding_minor"],{4:6,9:4})
        self.assertEqual(quote["beneficiary_operating_loss_minor"],{4:0,9:0})
        with self.assertRaises(ValueError):
            settlement_preview(gross_minor=100, refund_minor=80,
                dispute_loss_minor=21, fee_minor=0, expense_minor=0,
                reserve_minor=0, shares={4:6000,9:4000})

    def test_model_a_rejects_invalid_amounts(self):
        args = dict(gross_minor=100, refund_minor=0, fee_minor=1,
                    expense_minor=0, reserve_minor=0, shares={4:5000,9:5000})
        for bad in ({"refund_minor":101}, {"fee_minor":-1},
                    {"reserve_minor":True}, {"expense_minor":1.5}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                settlement_preview(**(args | bad))

    def test_reject_invalid(self):
        for shares in ({4: 5000, 9: 4999}, {4: -1, 9: 10001}, {4: 10000},
                       {4: 0, 9: 10000}, {4: 5000, 9: True}, {4: 10000, 9: 0}):
            with self.subTest(shares=shares), self.assertRaises(ValueError):
                allocate_minor_units(100, shares)
        for amount in (-1, 1.0, True):
            with self.assertRaises(ValueError):
                allocate_minor_units(amount, {4: 5000, 9: 5000})
        for ids in ([4], [4, 4], [4, 9, 9]):
            with self.assertRaises(ValueError):
                equal_shares(ids)


if __name__ == "__main__":
    unittest.main()

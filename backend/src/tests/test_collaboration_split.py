"""Pure split math for the disabled-payment sandbox."""
import unittest

from collaboration_split import allocate_minor_units, equal_shares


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

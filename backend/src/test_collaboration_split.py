"""Original standalone allocation checks kept from the financial test branch."""
import unittest

from collaboration_split import allocate_minor_units


class AllocationTests(unittest.TestCase):
    def test_equal(self):
        self.assertEqual(allocate_minor_units(100000, {1: 5000, 2: 5000}),
                         {1: 50000, 2: 50000})

    def test_rounding(self):
        self.assertEqual(allocate_minor_units(101, {2: 5000, 1: 5000}),
                         {1: 51, 2: 50})

    def test_custom(self):
        self.assertEqual(allocate_minor_units(1000, {1: 7000, 2: 3000}),
                         {1: 700, 2: 300})

    def test_invalid(self):
        for shares in ({1: 5000, 2: 4999}, {1: -1, 2: 10001}, {1: 10000}):
            with self.assertRaises(ValueError):
                allocate_minor_units(100, shares)


if __name__ == "__main__":
    unittest.main()

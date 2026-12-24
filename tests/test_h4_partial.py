import unittest

from src.h4 import aggregate_hourly_to_h4


def bar(t, low=99.0):
    return {"time": t, "open": 100.0, "high": 101.0, "low": low, "close": 100.0}


class PartialH4Tests(unittest.TestCase):
    def test_closed_block_with_missing_hour_is_kept_with_its_low(self):
        base = 14400 * 1000
        rows = aggregate_hourly_to_h4([bar(base), bar(base + 3600, low=90.0), bar(base + 14400)])
        self.assertEqual([r["time"] for r in rows], [base])
        self.assertEqual(rows[0]["low"], 90.0)

    def test_block_still_forming_is_excluded(self):
        base = 14400 * 1000
        self.assertEqual(aggregate_hourly_to_h4([bar(base), bar(base + 3600)]), [])


if __name__ == "__main__":
    unittest.main()

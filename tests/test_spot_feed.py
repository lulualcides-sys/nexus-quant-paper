import struct
import unittest

from src import spot_feed

DAY = 1_796_083_200  # meia-noite UTC
assert DAY % 86400 == 0


def minute(sec, o, c, low, high, volume=1.0):
    return struct.pack(">5If", sec, *(int(v * 1000) for v in (o, c, low, high)), volume)


class SpotFeedTests(unittest.TestCase):
    def test_minutes_become_hour_and_closed_market_is_ignored(self):
        bars = {}
        data = minute(0, 3650, 3651, 3649, 3652) + minute(60, 3651, 3655, 3640, 3656) \
            + minute(3600, 3655, 3655, 3655, 3655, 0.0)
        spot_feed.add_candles(bars, data, DAY)
        self.assertEqual(list(bars), [DAY])
        self.assertEqual((bars[DAY]["open"], bars[DAY]["low"], bars[DAY]["high"], bars[DAY]["close"]),
                         (3650, 3640, 3656, 3655))

    def test_refused_file_does_not_advance_past_it(self):
        def download(url):
            if url.endswith("02h_ticks.bi5"):
                raise RuntimeError("503")
            return struct.pack(">3I2f", 0, 3651000, 3650000, 1.0, 1.0)

        cache = {"source": "x", "until": DAY, "bars": []}
        result = spot_feed.update(cache, DAY + 8 * 3600, download=download)
        self.assertEqual(result["until"], DAY + 2 * 3600)
        self.assertEqual([b["time"] for b in result["bars"]], [DAY, DAY + 3600])


if __name__ == "__main__":
    unittest.main()

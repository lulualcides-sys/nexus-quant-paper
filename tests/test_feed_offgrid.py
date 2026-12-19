"""Regressão: candles H1 fora da hora cheia (pregão reduzido) não podem derrubar o feed do ouro.

Em 27/11/2026 o Yahoo devolveu 4 candles de GC=F em :30. A validação rejeitava o lote
inteiro (``timestamp desalinhado``) e os 10 robôs de ouro paravam de atualizar por meses.
Candles fora da grade são descartados e contados; nada é inventado ou reamostrado.
"""
import unittest

from src.feed import parse_yahoo, drop_off_grid
from src.market_quality import validate_bars

H = 3600
START = 1_790_000_400 - (1_790_000_400 % H)  # hora cheia


def payload(stamps):
    n = len(stamps)
    px = [2000.0 + i * 0.1 for i in range(n)]
    return {"chart": {"result": [{
        "timestamp": stamps,
        "indicators": {"quote": [{
            "open": px, "high": [p + 1 for p in px],
            "low": [p - 1 for p in px], "close": px}]}}]}}


class OffGridCandlesTests(unittest.TestCase):
    def test_half_hour_candles_are_dropped_not_fatal(self):
        stamps = [START + i * H for i in range(300)]
        stamps[100] += 1800  # um candle quebrado no meio da série
        stamps[101] += 1800
        now = stamps[-1] + 2 * H
        bars = drop_off_grid(parse_yahoo(payload(stamps), now))
        self.assertEqual(len(bars), 298)
        self.assertTrue(all(b["time"] % H == 0 for b in bars))
        # a série filtrada passa na validação que antes falhava
        validate_bars(bars, now=now, interval=H, min_bars=245,
                      max_age=12 * H, continuous=False)

    def test_clean_series_is_unchanged(self):
        stamps = [START + i * H for i in range(300)]
        now = stamps[-1] + 2 * H
        self.assertEqual(len(drop_off_grid(parse_yahoo(payload(stamps), now))), 300)

    def test_still_fails_closed_when_too_few_candles_remain(self):
        stamps = [START + i * H + 1800 for i in range(300)]  # tudo fora da grade
        now = stamps[-1] + 2 * H
        bars = drop_off_grid(parse_yahoo(payload(stamps), now))
        self.assertEqual(bars, [])
        with self.assertRaises(ValueError):
            validate_bars(bars, now=now, interval=H, min_bars=245,
                          max_age=12 * H, continuous=False)


if __name__ == "__main__":
    unittest.main()

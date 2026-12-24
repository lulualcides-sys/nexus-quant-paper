import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src import restart_gap
from src.gold_forward import STUDY

START = 1_790_000_000 // 14400 * 14400
BARS = [{"time": START + 3600 * i, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}
        for i in range(1600)]


def write(root, mark, position):
    (root / "state").mkdir()
    books = {k: {"equity": 5000.0, "position": None, "closed": []} for k in STUDY}
    books[STUDY[0]]["position"] = dict(position) if position else None
    path = root / "state" / "selected_gold_v2.json"
    path.write_text(json.dumps({"schema": 1, "paper_only": True, "h4_watermark": mark, "books": books}))
    return path


class RestartGapTests(unittest.TestCase):
    def test_long_gap_closes_old_position_and_opens_nothing(self):
        position = {"side": 1, "entry": 100.0, "start": START, "qty": 1.0,
                    "stop": 99.5, "target": 200.0, "held_bars": 0}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = write(root, START, position)
            self.assertEqual(restart_gap.apply(BARS, root), ["selected_gold_v2.json"])
            state = json.loads(path.read_text())
            self.assertEqual(state["h4_watermark"], BARS[-1]["time"] // 14400 * 14400)
            self.assertTrue(all(b["position"] is None for b in state["books"].values()))
            closed = [t for b in state["books"].values() for t in b["closed"]]
            self.assertEqual(len(closed), 1)
            self.assertTrue(closed[0]["reconciled_from_feed_gap"])

    def test_weekend_sized_gap_is_left_to_the_normal_engine(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            mark = BARS[-1]["time"] // 14400 * 14400 - 3 * 86400
            path = write(root, mark, None)
            original = path.read_text()
            self.assertEqual(restart_gap.apply(BARS, root), [])
            self.assertEqual(path.read_text(), original)


if __name__ == "__main__":
    unittest.main()

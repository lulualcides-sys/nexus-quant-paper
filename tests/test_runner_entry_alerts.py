"""Alertas de entrada/saída virtuais religados (ouro H4 + BB20), sem spam.

Escopo decidido em 16/12/2026: robôs de ouro (convencionais e alavancados) e BB20 USD/CAD.
Os 15 robôs H1 experimentais NÃO avisam entrada (não validados; geram ruído).
"""
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from src import runner

NOW = int(datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc).timestamp())
POS = {"side": 1, "entry": 2650.5, "start": NOW - 600}


def book(position=None):
    return {"books": {"channel20": {"position": position, "closed": []}}}


def bb_book(position=None):
    return {"position": position, "closed": [], "last_reason": "ok"}


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def bars(now):
    return [{"time": now - 3600, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0}]


class EntryAlertTests(unittest.TestCase):
    def setUp(self):
        self.td = TemporaryDirectory()
        td = Path(self.td.name)
        self.gold, self.lev, self.bb = td / "g.json", td / "l.json", td / "b.json"
        self.outbox = td / "alerts.json"
        for f in (self.gold, self.lev):
            write(f, book())
        write(self.bb, bb_book())
        self.sent = []
        self.send = lambda m: self.sent.append(m) or True
        self.patches = [
            patch.object(runner, "GOLD_STATE", self.gold),
            patch.object(runner, "LEV_STATE", self.lev),
            patch.object(runner, "BB_STATE", self.bb),
            patch.object(runner, "ALERTS_OUTBOX", self.outbox),
            patch.object(runner, "scan_market", return_value=0),
            patch.object(runner, "fetch_usdcad_m15", return_value=[]),
            patch.object(runner, "process_leveraged", return_value=book()),
            patch.object(runner, "process_momentum60", return_value={"entries": []}),
            patch.object(runner, "process_atlas", return_value={"entries": []}),
            patch.object(runner, "process_wti_filtered", return_value={"book": {"entries": []}}),
            patch.object(runner, "h1_diagnostics", return_value={}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.td.cleanup()

    def scan(self, h1=None):
        shadow = h1 or {"books": {}, "watermarks": {}, "unavailable": []}
        with patch.object(runner, "process_h1", return_value=shadow):
            runner.run("scan", now=NOW, fetch=lambda a, n: bars(n), send=self.send,
                       statefile=Path(self.td.name) / "s.json", reports=Path(self.td.name) / "r")

    def test_new_gold_entry_is_alerted_once(self):
        with patch.object(runner, "process_gold", return_value=book(POS)):
            self.scan()
            self.scan()  # mesma entrada na varredura seguinte
        # o "prior" em disco continua sem posição (o estado só é gravado no commit do workflow);
        # a deduplicação é pelo id do evento no outbox
        self.assertEqual(len(self.sent), 1)
        self.assertIn("ENTRADA virtual", self.sent[0])
        self.assertIn("COMPRA", self.sent[0])

    def test_no_change_sends_nothing(self):
        with patch.object(runner, "process_gold", return_value=book()):
            self.scan()
        self.assertEqual(self.sent, [])

    def test_bb20_entry_in_m15_mode_is_alerted(self):
        with patch.object(runner, "process_bb20", return_value=bb_book(POS)):
            runner.run("mtf", now=NOW, send=self.send)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("BB20", self.sent[0])

    def test_experimental_h1_entries_are_not_alerted(self):
        h1_prior = {"books": {"x": {"position": None, "closed": []}}}
        h1_after = {"books": {"x": {"position": POS, "closed": []}},
                    "watermarks": {}, "unavailable": []}
        with patch.object(runner, "process_gold", return_value=book()):
            self.scan(h1=h1_after)
        self.assertEqual(self.sent, [])

    def test_failed_telegram_keeps_alert_for_next_run(self):
        with patch.object(runner, "process_gold", return_value=book(POS)):
            with patch.object(runner, "process_h1", return_value={"books": {}, "watermarks": {}, "unavailable": []}):
                runner.run("scan", now=NOW, fetch=lambda a, n: bars(n), send=lambda m: False,
                           statefile=Path(self.td.name) / "s.json", reports=Path(self.td.name) / "r")
        state = json.loads(self.outbox.read_text(encoding="utf-8"))
        self.assertEqual(len(state["pending"]), 1)


if __name__ == "__main__":
    unittest.main()

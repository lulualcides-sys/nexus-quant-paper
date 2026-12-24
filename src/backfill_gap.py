"""Recalcula UMA VEZ o período em que o feed de ouro ficou parado.

Parte dos estados anteriores à parada (diretório `--old`), aplica as mesmas
regras aos candles observados e marca tudo o que nasceu no período com
`recalculated: true`, para nunca se confundir com registro feito na hora.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
from pathlib import Path

from research.screen_v2 import aggregate_hourly_to_h4

from . import atlas_vector, experimental_h1, gold_forward, leveraged_gold, momentum60_shadow
from .compact_digest import _when
from .feed import parse_yahoo
from .market_quality import validate_bars

MARKER = Path("reports/backfill/ouro.txt")
URL = "https://query1.finance.yahoo.com/v8/finance/chart/GC%3DF?interval=60m&range=1y"
MODULES = (gold_forward, leveraged_gold, momentum60_shadow, atlas_vector, experimental_h1)


def fetch(now):
    request = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=40) as response:
        bars = [b for b in parse_yahoo(json.load(response), now) if b["time"] % 3600 == 0]
    validate_bars(bars, now=now, max_age=12 * 3600)
    return bars


def _books(module, state):
    """(nome, livro, marca d'água anterior) somente para ouro."""
    if module is experimental_h1:
        mark = state["watermarks"]["XAUUSD"]
        return [("H1 " + s, state["books"]["XAUUSD:" + s], mark) for s in experimental_h1.STRATEGIES]
    mark = state["h4_watermark"]
    if module is gold_forward:
        return [(gold_forward.DISPLAY[k], b, mark) for k, b in state["books"].items()]
    if module is leveraged_gold:
        return [(leveraged_gold.CONFIG[k][1], b, mark) for k, b in state["books"].items()]
    return [("Momentum60" if module is momentum60_shadow else "ATLAS", state, mark)]


def _start(item):
    return item.get("entry_ts", item.get("start"))


def replay(old, root, hourly):
    """Grava os estados recalculados e devolve o relatório em texto."""
    h4_times = [b["time"] for b in aggregate_hourly_to_h4(hourly)]
    results, lines, count, total = {}, [], 0, 0.0
    for module in MODULES:
        state = json.loads((Path(old) / module.FILE.name).read_text(encoding="utf-8"))
        marks = [(name, mark) for name, _, mark in _books(module, state)]
        mark = marks[0][1]
        # Os motores ignoram candles antes do índice de aquecimento: exigir folga.
        times = [b["time"] for b in hourly] if module is experimental_h1 else h4_times
        if mark not in times or times.index(mark) < 250:
            raise ValueError(f"{module.FILE.name}: histórico não cobre a parada")
        if module is experimental_h1:
            state = module.update(state, {"XAUUSD": hourly})
        else:
            state = module.update(state, hourly)
        for name, book, _ in _books(module, state):
            for item in book.get("closed", []) + book.get("entries", []):
                if _start(item) > mark:
                    item["recalculated"] = True
            position = book.get("position")
            if position and _start(position) > mark:
                position["recalculated"] = True
            trades = [t for t in book["closed"] if t["exit_ts"] > mark]
            opened = [position] if position and _start(position) > mark else []
            if not trades and not opened:
                continue
            lines.append(f"\n{name}")
            for t in trades:
                side = "COMPRA" if t["side"] > 0 else "VENDA"
                lines.append(f"  {_when(_start(t))} {side} {t['entry']:.2f} → {_when(t['exit_ts'])}"
                             f" {t['exit']:.2f} | US$ {t['net_usd']:+.2f}")
                count += 1
                total += t["net_usd"]
            for p in opened:
                side = "COMPRA" if p["side"] > 0 else "VENDA"
                lines.append(f"  {_when(_start(p))} {side} {p['entry']:.2f} → ainda aberta")
        results[module.FILE] = state
    # Só grava depois que todos os motores passaram.
    for path, state in results.items():
        (Path(root) / path).write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n",
                                       encoding="utf-8")
    head = ("OURO — PERÍODO PARADO, RECALCULADO DEPOIS (virtual, não acompanhado ao vivo)\n"
            f"Operações encerradas: {count} | resultado: US$ {total:+.2f}")
    report = head + "\n" + "\n".join(lines) + "\n"
    (Path(root) / MARKER).parent.mkdir(parents=True, exist_ok=True)
    (Path(root) / MARKER).write_text(report, encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--old", required=True)
    args = parser.parse_args()
    if MARKER.exists():
        raise SystemExit("Período já recalculado; nada a fazer.")
    print(replay(args.old, Path("."), fetch(int(time.time()))))

"""Recalcula UMA VEZ o período em que o feed de ouro ficou parado.

Parte dos estados anteriores à parada (diretório `--old`), aplica as mesmas
regras aos candles observados e marca tudo o que nasceu no período com
`recalculated: true`, para nunca se confundir com registro feito na hora.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from src.h4 import aggregate_hourly_to_h4

from . import atlas_vector, experimental_h1, gold_forward, leveraged_gold, momentum60_shadow
from . import spot_feed
from .compact_digest import _when

MARKER = Path("reports/backfill/ouro.txt")
MODULES = (gold_forward, leveraged_gold, momentum60_shadow, atlas_vector, experimental_h1)


def fetch(now):
    """XAUUSD spot; monta o cache completo na primeira vez."""
    bars = spot_feed.load(now, budget=1500)
    if now - bars[-1]["time"] > 6 * 3600:
        raise ValueError("Download incompleto do XAUUSD; rodar de novo")
    return bars


def rebase(position, opens):
    """Posição aberta antes da troca de fonte: mesma operação em preço spot.

    Desloca entrada, stop e alvo pela diferença (spot - futuro) na hora da entrada.
    """
    start = position.get("start", position.get("entry_ts"))
    basis = opens[start] - position["entry"]
    for key in ("entry", "stop", "target", "best_close"):
        if position.get(key) is not None:
            position[key] += basis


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
        opens = {b["time"]: b["open"] for b in
                 (hourly if module is experimental_h1 else aggregate_hourly_to_h4(hourly))}
        for _, book, _ in _books(module, state):
            if book.get("position"):
                rebase(book["position"], opens)
        if module is atlas_vector:
            state["pending"] = None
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
    head = ("XAUUSD SPOT — PERÍODO PARADO, RECALCULADO DEPOIS (virtual, não acompanhado ao vivo)\n"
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

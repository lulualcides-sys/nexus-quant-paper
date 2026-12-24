"""Recomeço após parada longa do feed de ouro, SEM entradas retroativas.

Se o último candle processado ficou mais de 5 dias para trás, o período parado
não gera operações novas. Posições já abertas têm stop/alvo/tempo conferidos nos
candles observados (marcados `reconciled_from_feed_gap`) e a marca d'água salta
para o candle atual. Fins de semana e feriados não atingem o limite.
"""
from __future__ import annotations

import json
from pathlib import Path

from research.screen_v2 import aggregate_hourly_to_h4

from . import atlas_vector, experimental_h1, gold_forward, leveraged_gold, momentum60_shadow
from .strategies import make_indicators

GAP_SECONDS = 5 * 86400


def _exits_only(book, mark, stamps, one_bar):
    """Roda só a gestão de saída; os motores nunca reentram no candle da saída."""
    before = len(book["closed"])
    for i, ts in enumerate(stamps):
        if ts <= mark:
            continue
        if book["position"] is None:
            break
        one_bar(i)
    for trade in book["closed"][before:]:
        trade["reconciled_from_feed_gap"] = True


def _restart(state, key, stamps):
    mark = state.get(key)
    # Sem a marca nos candles não há como auditar: o motor original decide.
    return mark if mark in stamps and stamps[-1] - mark > GAP_SECONDS else None


def apply(hourly, root=Path(".")):
    """Devolve os arquivos reiniciados. Chamar antes dos motores."""
    h4 = aggregate_hourly_to_h4(hourly)
    h4_t = [b["time"] for b in h4]
    h1_t = [b["time"] for b in hourly]
    ind4 = make_indicators(h4)
    done = []

    def handle(module, work):
        path = Path(root) / module.FILE
        if not path.exists():
            return
        state = json.loads(path.read_text(encoding="utf-8"))
        if work(state):
            path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            done.append(path.name)

    def conventional(state):
        mark = _restart(state, "h4_watermark", h4_t)
        if mark is None:
            return False
        for key, book in state["books"].items():
            _exits_only(book, mark, h4_t,
                        lambda i: gold_forward.evaluate_bar(book, key, h4, ind4, i))
        state["h4_watermark"] = h4_t[-1]
        return True

    def leveraged(state):
        mark = _restart(state, "h4_watermark", h4_t)
        if mark is None:
            return False
        for key, book in state["books"].items():
            _exits_only(book, mark, h4_t,
                        lambda i: leveraged_gold.one_bar(book, key, h4, ind4, i,
                                                         mode=leveraged_gold.LIVE_POLICY))
        state["h4_watermark"] = h4_t[-1]
        return True

    def momentum(state):
        mark = _restart(state, "h4_watermark", h4_t)
        if mark is None:
            return False
        _exits_only(state, mark, h4_t, lambda i: momentum60_shadow.step(state, h4, ind4, i))
        state["h4_watermark"] = h4_t[-1]
        return True

    def atlas(state):
        bars = atlas_vector.aggregate_h4(hourly)
        stamps = [b["time"] for b in bars]
        mark = _restart(state, "h4_watermark", stamps)
        if mark is None:
            return False
        state["pending"] = None  # sinal anterior à parada não é executado depois
        _exits_only(state, mark, stamps, lambda i: atlas_vector.step(state, bars, i))
        state["h4_watermark"] = stamps[-1]
        return True

    def h1(state):
        mark = _restart(state["watermarks"], "XAUUSD", h1_t)
        if mark is None:
            return False
        ind1 = make_indicators(hourly)
        for strategy in experimental_h1.STRATEGIES:
            book = state["books"][experimental_h1.bot_key("XAUUSD", strategy)]
            _exits_only(book, mark, h1_t,
                        lambda i: experimental_h1.step(book, "XAUUSD", strategy, hourly, ind1, i,
                                                       allow_new_entry=False))
        state["watermarks"]["XAUUSD"] = h1_t[-1]
        return True

    for module, work in ((gold_forward, conventional), (leveraged_gold, leveraged),
                         (momentum60_shadow, momentum), (atlas_vector, atlas),
                         (experimental_h1, h1)):
        try:
            handle(module, work)
        except Exception as error:
            print(f"::warning::Recomeço pendente em {module.FILE.name}: {str(error)[:150]}")
    return done

"""Fechamento compacto para Telegram. Somente leitura: nunca cria ou altera operações."""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from zoneinfo import ZoneInfo

from .gold_forward import DISPLAY, STUDY, day_of, scorecard
from .leveraged_gold import CONFIG as LEV, stats as lev_stats
from .momentum60_shadow import CAPITAL as MOM_CAPITAL

TZ = ZoneInfo("America/Sao_Paulo")
# Folga para fim de semana/feriado antes de declarar um grupo parado.
STALE_SECONDS = 3 * 86400


def _when(ts):
    return datetime.fromtimestamp(ts, timezone.utc).astimezone(TZ).strftime("%d/%m")


def _icon(value):
    return "🟢" if value > 0.004 else "🔴" if value < -0.004 else "⚪"


def _money(value):
    return f"{'+' if value >= 0 else '−'}US$ {abs(value):,.2f}"


def _today(closed, day, shift=0):
    return [t for t in closed if day_of(t["exit_ts"] + shift) == day
            and not t.get("reconciled_from_feed_gap")]


def _opened(book, day):
    starts = {int(t["entry_ts"]) for t in book.get("closed", [])}
    starts |= {int(e["entry_ts"]) for e in book.get("entries", [])}
    position = book.get("position")
    if position is not None:
        starts.add(int(position.get("start", position.get("entry_ts"))))
    return sum(day_of(ts) == day for ts in starts)


def digest(day, gold, lev, now, h1=None, momentum=None):
    """SOMENTE OURO (XAUUSD): 10 H4 + 3 H1 + Momentum60.

    Grupos sem estado ou sem candle recente aparecem como PARADOS, nunca como zero."""
    groups = []  # (nome, qtde, books, último candle, capital inicial por livro)
    groups.append(("Ouro H4", 10, list(gold["books"].values()) + list(lev["books"].values()),
                   min(gold["h4_watermark"], lev["h4_watermark"])))
    gold_h1 = [b for k, b in h1["books"].items() if k.startswith("XAUUSD:")] if h1 else []
    groups.append(("Ouro H1", 3, gold_h1 or None,
                   h1.get("watermarks", {}).get("XAUUSD") if h1 else None))
    groups.append(("Momentum60 H4", 1, [momentum] if momentum else None,
                   momentum.get("h4_watermark") if momentum else None))

    stopped = []
    active = 0
    entries = exits = 0
    day_pnl = 0.0
    lines_groups = []
    for name, size, books, mark in groups:
        if books is None:
            stopped.append((name, size, None))
            lines_groups.append(f"⏸ {name} ({size}): sem dados")
            continue
        stale = mark is not None and now - mark > STALE_SECONDS
        if stale:
            stopped.append((name, size, mark))
        else:
            active += size
        g_entries = sum(_opened(b, day) for b in books)
        trades = [t for b in books for t in _today(b["closed"], day)]
        net = sum(t["net_usd"] for t in trades)
        entries += g_entries
        exits += len(trades)
        day_pnl += net
        start = {"Ouro H4": 5000.0, "Momentum60 H4": MOM_CAPITAL}.get(name, 1000.0)
        total = sum(b["equity"] - start for b in books)
        opened = sum(b.get("position") is not None for b in books)
        if stale:
            lines_groups.append(f"⏸ <b>{name}</b> ({size}): PARADO desde {_when(mark)}"
                                f" · acum. {_money(total)}")
        else:
            lines_groups.append(f"{_icon(net)} <b>{name}</b> ({size}): {g_entries} entr. · {len(trades)} saídas"
                                f" · dia {_money(net)} · acum. {_money(total)} · {opened} abertas")

    out = [f"<b>📊 NEXUS QUANT OURO — {escape(day)}</b>", "<i>Virtual • sem ordens reais</i>", ""]
    if stopped:
        count = sum(size for _, size, _ in stopped)
        out += [f"🚨 <b>{count} DE 14 ROBÔS DE OURO SEM ATUALIZAÇÃO</b>",
                "Zero entradas neles significa falta de dados, não falta de sinal.", ""]
    else:
        out += [f"✅ <b>{active}/14 robôs de ouro atualizados</b>", ""]

    scope = " (só robôs ativos)" if stopped else ""
    out += [f"<b>📌 HOJE{scope}</b>",
            f"Entradas: <b>{entries}</b> · Saídas: <b>{exits}</b> · Resultado: <b>{_money(day_pnl)}</b>",
            "", "<b>🤖 GRUPOS</b>", *lines_groups]

    ranking = [(DISPLAY[k], scorecard(gold["books"][k])["pnl"], gold["books"][k]) for k in STUDY]
    ranking += [(LEV[k][1], lev_stats(lev["books"][k])["pnl_usd"], lev["books"][k]) for k in LEV]
    ranking.sort(key=lambda item: item[1], reverse=True)
    out += ["", "<b>🏅 TOP 3 OURO (acumulado)</b>"]
    out += [f"{medal} {escape(name)}: {_money(pnl)}"
            for medal, (name, pnl, _) in zip(("🥇", "🥈", "🥉"), ranking)]

    open_lines = []
    for name, _, book in ranking:
        p = book.get("position")
        if p:
            side = "COMPRA" if p["side"] > 0 else "VENDA"
            open_lines.append(f"• {escape(name)}: {side} {p['entry']:.2f} ({_when(p['start'])})")
    if open_lines:
        out += ["", "<b>📍 POSIÇÕES ABERTAS</b>", *open_lines]

    everything = [b for _, _, books, _ in groups if books for b in books]
    redone = sum(bool(t.get("recalculated")) for b in everything for t in b.get("closed", []))
    if redone:
        out += ["", f"♻️ Acumulado inclui {redone} operações do período parado, recalculadas depois."]

    out += ["", f"🕒 Último candle ouro H4: {_when(min(gold['h4_watermark'], lev['h4_watermark']))}"
                " XAUUSD spot (snapshot, sem preço ao vivo)."]
    return "\n".join(out)

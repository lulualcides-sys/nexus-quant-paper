"""Candles H4 para os robôs ao vivo, incluindo blocos com horas faltando.

Um bloco entra quando já terminou: tem a 4ª hora ou existe candle posterior.
Assim stop e alvo também são conferidos em pausas diárias e feriados.
(`research.screen_v2` mantém a regra estrita para os backtests históricos.)
"""


def aggregate_hourly_to_h4(hourly):
    buckets = {}
    for bar in sorted(hourly, key=lambda r: r["time"]):
        buckets.setdefault((int(bar["time"]) // 14400) * 14400, {})[int(bar["time"])] = bar
    newest = max(buckets, default=0)
    bars = []
    for stamp in sorted(buckets):
        group = [buckets[stamp][t] for t in sorted(buckets[stamp])]
        if stamp == newest and stamp + 3 * 3600 not in buckets[stamp]:
            continue  # ainda em formação
        bars.append({"time": stamp, "open": group[0]["open"],
                     "high": max(r["high"] for r in group),
                     "low": min(r["low"] for r in group), "close": group[-1]["close"]})
    return bars

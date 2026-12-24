"""XAUUSD spot (BID) da Dukascopy em candles H1, com cache incremental.

O cache só avança sobre horas realmente baixadas: se o servidor recusar um
arquivo, para ali e tenta de novo na próxima execução, sem pular candles.
"""
from __future__ import annotations

import json
import lzma
import struct
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import feed
from .market_quality import validate_bars

BASE = "https://datafeed.dukascopy.com/datafeed/XAUUSD"
CACHE = Path("state/xauusd_spot_h1.json")
HISTORY_MONTHS = 6
KEEP_SECONDS = 220 * 86400
PUBLISH_DELAY = 1800  # só pede uma hora 30 min depois de encerrada


def _download(url, tries=7):
    """Bytes descompactados; None se o arquivo não existe."""
    error = None
    for attempt in range(tries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
            return lzma.decompress(raw) if raw else b""
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            error = exc
        except (OSError, lzma.LZMAError) as exc:
            error = exc
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Dukascopy indisponível: {str(error)[:80]}")


def _add(bars, ts, o, h, l, c, volume):
    hour = ts - ts % 3600
    bar = bars.get(hour)
    if bar is None:
        bars[hour] = {"time": hour, "open": o, "high": h, "low": l, "close": c, "volume": volume}
    else:
        bar["high"] = max(bar["high"], h)
        bar["low"] = min(bar["low"], l)
        bar["close"] = c
        bar["volume"] += volume


def add_candles(bars, data, origin):
    """Arquivo de candles: segundos, abertura, fechamento, mínima, máxima, volume."""
    for sec, o, c, l, h, volume in struct.iter_unpack(">5If", data):
        if volume > 0:
            _add(bars, origin + sec, o / 1000, h / 1000, l / 1000, c / 1000, volume)


def add_ticks(bars, data, origin):
    for ms, _ask, bid, _ask_vol, bid_vol in struct.iter_unpack(">3I2f", data):
        price = bid / 1000
        _add(bars, origin + ms // 1000, price, price, price, price, bid_vol)


def _month_start(year, month):
    return int(datetime(year, month, 1, tzinfo=timezone.utc).timestamp())


def update(cache, now, *, budget=240, download=_download):
    today = now - now % 86400
    if cache is None:
        d = datetime.fromtimestamp(now, timezone.utc)
        year, month = d.year, d.month - HISTORY_MONTHS
        if month < 1:
            year, month = year - 1, month + 12
        cache = {"source": "Dukascopy XAUUSD BID", "until": _month_start(year, month), "bars": []}
    bars = {b["time"]: b for b in cache["bars"]}
    cursor = cache["until"]
    deadline = time.monotonic() + budget
    while cursor + 3600 <= now - PUBLISH_DELAY and time.monotonic() < deadline:
        d = datetime.fromtimestamp(cursor, timezone.utc)
        path = f"{BASE}/{d.year}/{d.month - 1:02d}"
        try:
            following = _month_start(d.year + (d.month == 12), d.month % 12 + 1)
            if cursor == _month_start(d.year, d.month) and following <= today:
                data = download(f"{path}/BID_candles_hour_1.bi5")
                if data:
                    add_candles(bars, data, cursor)
                    cursor = following
                    continue
            if cursor % 86400 == 0 and cursor + 86400 <= today:
                data = download(f"{path}/{d.day:02d}/BID_candles_min_1.bi5")
                if data is not None or today - cursor > 2 * 86400:
                    add_candles(bars, data or b"", cursor)
                    cursor += 86400
                    continue
            data = download(f"{path}/{d.day:02d}/{d.hour:02d}h_ticks.bi5")
            if not data and now - cursor < 3 * 3600:
                break  # ainda não publicado
            add_ticks(bars, data or b"", cursor)
            cursor += 3600
        except RuntimeError as exc:
            print(f"::warning::{exc}; retoma em {d:%d/%m %H}h UTC na próxima execução")
            break
    kept = [{**bars[t], **{k: round(bars[t][k], 3) for k in ("open", "high", "low", "close", "volume")}}
            for t in sorted(bars) if t >= now - KEEP_SECONDS]
    return {"source": cache["source"], "until": cursor, "bars": kept}


def load(now, path=CACHE, budget=240):
    path = Path(path)
    cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    cache = update(cache, now, budget=budget)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, separators=(",", ":")) + "\n", encoding="utf-8")
    bars = [b for b in cache["bars"] if b["time"] < cache["until"]]
    validate_bars(bars, now=now, max_age=12 * 3600)
    return bars


def get_bars(asset, now=None):
    """Mesma assinatura do feed antigo; ouro vem do spot XAUUSD."""
    if asset.ticker != "GC=F":
        return feed.get_bars(asset, now)
    return load(int(now if now is not None else time.time()))

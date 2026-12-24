"""Sonda somente leitura: qual fonte pública de XAUUSD spot responde."""
import json, lzma, struct, urllib.request
from datetime import datetime, timedelta, timezone

def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

now = datetime.now(timezone.utc)
base = "https://datafeed.dukascopy.com/datafeed/XAUUSD"
for back in (0, 1, 2, 3, 30, 90):
    d = now - timedelta(days=back)
    url = f"{base}/{d.year}/{d.month-1:02d}/{d.day:02d}/BID_candles_min_1.bi5"
    try:
        raw = get(url)
        data = lzma.decompress(raw) if raw else b""
        rows = [struct.unpack(">5If", data[i:i+24]) for i in range(0, len(data), 24)]
        live = [r for r in rows if r[5] > 0]
        print("DUKA-M1", d.date(), len(rows), len(live), live[-1][:5] if live else None)
    except Exception as e:
        print("DUKA-M1", d.date(), "ERR", str(e)[:80])
for back in (1, 2, 3, 5):
    d = now - timedelta(hours=back)
    url = f"{base}/{d.year}/{d.month-1:02d}/{d.day:02d}/{d.hour:02d}h_ticks.bi5"
    try:
        raw = get(url); data = lzma.decompress(raw) if raw else b""
        print("DUKA-TICK", d.strftime("%d %Hh"), len(data)//20,
              struct.unpack(">3I2f", data[:20]) if data else None)
    except Exception as e:
        print("DUKA-TICK", d.strftime("%d %Hh"), "ERR", str(e)[:80])
for name, url in (
    ("DUKA-H1-MES", f"{base}/{now.year}/{now.month-1:02d}/BID_candles_hour_1.bi5"),
    ("DUKA-H1-MESANT", f"{base}/{now.year}/{now.month-2:02d}/BID_candles_hour_1.bi5"),
    ("SWISSQUOTE", "https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/XAU/USD"),
    ("YAHOO-SPOT", "https://query1.finance.yahoo.com/v8/finance/chart/XAUUSD%3DX?interval=60m&range=5d"),
    ("STOOQ", "https://stooq.com/q/d/l/?s=xauusd&i=60"),
):
    try:
        raw = get(url)
        print(name, "OK", len(raw), raw[:120])
    except Exception as e:
        print(name, "ERR", str(e)[:80])

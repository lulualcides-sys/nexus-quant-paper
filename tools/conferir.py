import lzma, struct, time, urllib.request
from datetime import datetime, timedelta, timezone
base = "https://datafeed.dukascopy.com/datafeed/XAUUSD"
def get(label, url):
    err = None
    for attempt in range(6):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
            data = lzma.decompress(raw) if raw else b""
            print(label, "OK tentativa", attempt + 1, "bytes", len(data), flush=True)
            return data
        except Exception as e:
            err = str(e)[:60]
            if "404" in err: break
            time.sleep(3 * (attempt + 1))
    print(label, "ERR", err, flush=True)
now = datetime.now(timezone.utc)
print("AGORA", now.isoformat())
for back in (1, 2, 3, 6, 20):
    d = now - timedelta(hours=back)
    get(f"DUKA-TICK {d:%d %Hh}", f"{base}/{d.year}/{d.month-1:02d}/{d.day:02d}/{d.hour:02d}h_ticks.bi5")
for day in (22, 21, 18, 2):
    get(f"DUKA-M1 {day}", f"{base}/{now.year}/{now.month-1:02d}/{day:02d}/BID_candles_min_1.bi5")
for month in (11, 10, 9, 8, 7, 6):
    get(f"DUKA-H1 mes {month}", f"{base}/{now.year}/{month-1:02d}/BID_candles_hour_1.bi5")
get("DUKA-H1 mes atual", f"{base}/{now.year}/{now.month-1:02d}/BID_candles_hour_1.bi5")

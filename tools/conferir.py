"""Conferência somente leitura do período recalculado."""
import json, shutil, sys, tempfile, time
from pathlib import Path
from collections import Counter
from research import screen_v2
from src import backfill_gap as bg, gold_forward, leveraged_gold, momentum60_shadow, atlas_vector, experimental_h1

old = Path(sys.argv[1])
hourly = bg.fetch(int(time.time()))
full = screen_v2.aggregate_hourly_to_h4

def h4_map(bars): return {b["time"]: b for b in bars}
H4, H1 = h4_map(full(hourly)), h4_map(hourly)
AT = h4_map(atlas_vector.aggregate_h4(hourly))
problems, checked = [], 0
for module in bg.MODULES:
    now = json.loads(module.FILE.read_text())
    before = json.loads((old / module.FILE.name).read_text())
    candles = H1 if module is experimental_h1 else AT if module is atlas_vector else H4
    for (name, book, _), (_, prior, mark) in zip(bg._books(module, now), bg._books(module, before)):
        start = 1000.0 if module is experimental_h1 else 5000.0
        closed = book["closed"]
        if closed[:len(prior["closed"])] != prior["closed"]:
            problems.append(f"{name}: histórico antigo foi alterado")
        if abs(book["equity"] - start - sum(t["net_usd"] for t in closed)) > 0.01:
            problems.append(f"{name}: saldo não bate com a soma das operações")
        last_exit = 0
        for t in closed:
            a, b = bg._start(t), t["exit_ts"]
            if a < last_exit or b < a:
                problems.append(f"{name}: operações sobrepostas {a}")
            last_exit = b
            if not t.get("recalculated"): continue
            checked += 1
            if a not in candles or b not in candles:
                problems.append(f"{name}: candle ausente {a}/{b}"); continue
            if abs(candles[a]["open"] - t["entry"]) > 0.01:
                problems.append(f"{name} {a}: entrada {t['entry']} != abertura {candles[a]['open']}")
            if not candles[b]["low"] - 0.01 <= t["exit"] <= candles[b]["high"] + 0.01:
                problems.append(f"{name} {b}: saída {t['exit']} fora do candle")
print("operações conferidas:", checked, "| problemas:", len(problems))
for p in problems[:20]: print(" ", p)

buckets = Counter((b["time"] // 14400) * 14400 for b in hourly if b["time"] >= 1795651200)
print("blocos H4 desde 25/11:", len(buckets), "| incompletos (ignorados pelos robôs):",
      sum(n < 4 for n in buckets.values()))

def partial(bars):
    rows = {}
    for b in bars:
        rows.setdefault((b["time"] // 14400) * 14400, []).append(b)
    return [{"time": k, "open": v[0]["open"], "high": max(x["high"] for x in v),
             "low": min(x["low"] for x in v), "close": v[-1]["close"]} for k, v in sorted(rows.items())]

def run(label):
    root = Path(tempfile.mkdtemp()); (root / "state").mkdir()
    try:
        print(label, bg.replay(old, root, hourly).splitlines()[1])
    except Exception as e:
        print(label, "falhou:", e)

run("REPETIÇÃO mesma regra ->")
for m in (gold_forward, leveraged_gold, momentum60_shadow, bg):
    m.aggregate_hourly_to_h4 = partial
run("COM os candles ignorados ->")

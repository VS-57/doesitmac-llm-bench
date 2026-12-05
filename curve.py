#!/usr/bin/env python3
"""Temperature / power curve for one benchmark run, Does It Mac style (1920x1080 PNG).

Uses thermal.jsonl (continuous `macmon pipe` log) and the run's start time + duration from results.jsonl.
  ~/.local/share/doesitmac-venv/bin/python curve.py --engine sushi-qwen4-stq4 --test ctx --ctx 262144 --run 1 \
      --title "256K prompt: heat and power"
"""
import argparse, json, os
from datetime import datetime, timezone
from PIL import Image, ImageDraw
from chart import font, BG, FG, MUTED, GRID, GREEN, YELLOW, RED, HERE

def main(a):
    rows = [json.loads(l) for l in open(os.path.join(HERE, "results.jsonl"))]
    r = next(x for x in rows if x["engine"] == a.engine and x["test"] == a.test and (a.ctx is None or x.get("ctx") == a.ctx) and x["run"] == a.run)
    t0 = datetime.strptime(r["ts"], "%Y-%m-%d %H:%M:%S").astimezone().timestamp() - a.pad
    t1 = t0 + a.pad + r.get("total_s", 60) + a.pad
    pts = []
    for line in open(os.path.join(HERE, "thermal.jsonl")):
        try: d = json.loads(line)
        except Exception: continue
        ts = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
        if t0 <= ts <= t1: pts.append((ts - t0 - a.pad, d["temp"]["gpu_temp_avg"], d["temp"]["cpu_temp_avg"], d.get("all_power") or 0))
    if len(pts) < 3: raise SystemExit("no thermal samples in that window (was thermal.jsonl logging then?)")
    W, H = 1920, 1080
    im = Image.new("RGB", (W, H), BG); g = ImageDraw.Draw(im)
    g.text((90, 70), a.title, font=font(64), fill=FG)
    g.text((92, 150), r["label"].replace("  ·  ", " · "), font=font(30, "Regular"), fill=MUTED)
    L, R, T, B = 170, W - 170, 260, H - 160
    xs = [p[0] for p in pts]; xmin, xmax = min(xs), max(xs)
    tmin, tmax = 30, max(100, max(max(p[1], p[2]) for p in pts) + 5)
    wmax = max(10, max(p[3] for p in pts) * 1.15)
    X = lambda x: L + (x - xmin) / (xmax - xmin) * (R - L)
    YT = lambda t: B - (t - tmin) / (tmax - tmin) * (B - T)
    YW = lambda w: B - w / wmax * (B - T)
    for t in range(40, int(tmax) + 1, 10):
        g.line((L, YT(t), R, YT(t)), fill=GRID, width=2); g.text((L - 90, YT(t) - 16), f"{t}°C", font=font(26, "Regular"), fill=MUTED)
    for w in range(0, int(wmax) + 1, 20):
        g.text((R + 20, YW(w) - 16), f"{w} W", font=font(26, "Regular"), fill=MUTED)
    # test window shading
    g.rectangle((X(0), T, X(r.get("total_s", 0)), B), fill="#11161F")
    for idx, col, label in ((3, YELLOW, "Power (W)"), (2, MUTED, "CPU °C"), (1, RED, "GPU °C")):
        conv = YW if idx == 3 else YT
        g.line([(X(p[0]), conv(p[idx])) for p in pts], fill=col, width=5)
    peak_g = max(pts, key=lambda p: p[1]); peak_w = max(p[3] for p in pts)
    g.text((X(peak_g[0]) - 60, YT(peak_g[1]) - 56), f"{peak_g[1]:.0f}°C", font=font(40), fill=RED)
    lx = L
    for col, label in ((RED, "GPU temperature"), (MUTED, "CPU temperature"), (YELLOW, f"Power (peak {peak_w:.0f} W)")):
        g.rectangle((lx, H - 110, lx + 40, H - 96), fill=col); g.text((lx + 55, H - 122), label, font=font(28, "Regular"), fill=FG); lx += 520
    g.text((L, B + 14), "0 s", font=font(24, "Regular"), fill=MUTED)
    g.text((X(r.get("total_s", 0)) - 40, B + 14), f"{r.get('total_s', 0):.0f} s", font=font(24, "Regular"), fill=MUTED)
    g.text((W - 300, H - 70), "DOES IT MAC?", font=font(28), fill=GREEN)
    out = a.out or os.path.join(HERE, "charts", f"curve-{a.engine}-{a.test}-{a.ctx or ''}-run{a.run}.png")
    os.makedirs(os.path.dirname(out), exist_ok=True); im.save(out); print(out)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True); ap.add_argument("--test", required=True)
    ap.add_argument("--ctx", type=int); ap.add_argument("--run", type=int, default=1)
    ap.add_argument("--title", required=True); ap.add_argument("--pad", type=float, default=10, help="seconds shown before/after the run")
    ap.add_argument("--out")
    main(ap.parse_args())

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
    import style
    model, app, _ = style.parts(r["label"])
    what = f"reading a {r['ctx'] // 1024}K-token document" if r.get("ctx") else r["test"]
    g.text((92, 150), f"{style.short_model(r['label'])} · {app} · {what}", font=font(30, "Regular"), fill=MUTED)
    HOT, COOL, PWR = style.SLOTS[1], MUTED, style.SLOTS[0]   # GPU temp orange, CPU temp grey, power blue: fixed, never status colors
    L, R = 190, W - 330
    xs = [p[0] for p in pts]; xmin, xmax = min(xs), max(xs); dur = r.get("total_s", 0)
    X = lambda x: L + (x - xmin) / (xmax - xmin) * (R - L)
    def panel(T, B, lo, hi, step, unit, name):
        Y = lambda v: B - (v - lo) / (hi - lo) * (B - T)
        g.rectangle((X(0), T, X(dur), B), fill="#10141C")
        v = lo
        while v <= hi + 1e-6:
            g.line((L, Y(v), R, Y(v)), fill=GRID, width=2); g.text((L - 110, Y(v) - 16), f"{v:.0f}{unit}", font=font(26, "Regular"), fill=MUTED); v += step
        g.text((L, T - 44), name, font=font(28), fill=FG)
        return Y
    tmax = max(100, int(max(max(p[1], p[2]) for p in pts) / 10 + 1) * 10)
    YT = panel(280, 640, 40, tmax, 20, "°C", "Temperature")
    wtop = max(40, int(max(p[3] for p in pts) / 20 + 1) * 20)
    YW = panel(740, 920, 0, wtop, 20 if wtop <= 80 else 40, " W", "Power")
    g.line([(X(p[0]), YT(max(40, p[2]))) for p in pts], fill=COOL, width=4)
    g.line([(X(p[0]), YT(max(40, p[1]))) for p in pts], fill=HOT, width=5)
    g.line([(X(p[0]), YW(p[3])) for p in pts], fill=PWR, width=4)
    peak_g = max(pts, key=lambda p: p[1]); peak_w = max(p[3] for p in pts)
    busy = [p[3] for p in pts if 0 <= p[0] <= dur] or [0]
    g.ellipse((X(peak_g[0]) - 9, YT(peak_g[1]) - 9, X(peak_g[0]) + 9, YT(peak_g[1]) + 9), fill=HOT, outline=BG, width=3)
    g.text((X(peak_g[0]) - 70, YT(peak_g[1]) - 62), f"peak {peak_g[1]:.0f}°C", font=font(36), fill=FG)
    last = pts[-1]
    for col, name, y in ((HOT, "GPU", 300), (COOL, "CPU", 352)):
        g.rounded_rectangle((R + 40, y + 8, R + 68, y + 30), radius=5, fill=col); g.text((R + 82, y), name, font=font(30), fill=FG)
    g.rounded_rectangle((R + 40, 768, R + 68, 790), radius=5, fill=PWR); g.text((R + 82, 760), "whole Mac", font=font(30), fill=FG)
    g.text((R + 40, 806), f"avg {sum(busy) / len(busy):.0f} W", font=font(26, "Regular"), fill=MUTED); g.text((R + 40, 842), f"peak {peak_w:.0f} W", font=font(26, "Regular"), fill=MUTED)
    for t in range(0, int(dur) + 1, 30 if dur > 90 else 10):
        g.text((X(t) - 18, 932), f"{t}s", font=font(24, "Regular"), fill=MUTED)
    g.text((X(dur) + 8, 286), "done", font=font(24, "Regular"), fill=MUTED)
    g.text((90, H - 70), style.FOOTER, font=font(24, "Regular"), fill=MUTED)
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

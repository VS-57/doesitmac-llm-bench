#!/usr/bin/env python3
"""Thermal-aware local LLM benchmark for Apple Silicon.

One engine at a time: start it, run the tests, stop it. Before every test it waits until the
chip has cooled down (macmon temps), so back-to-back runs are not skewed by heat. Every result
records temps, power and GPU memory during that test.

  python3 bench.py --engines sushi-qwen4-stq4,mlx-qwen4-4bit
  python3 bench.py --engines sushi-qwen4-stq4 --tests short,ctx --ctx 4096,32768,131072 --runs 3
  python3 bench.py --engines lmstudio --lms-model qwen4-35b-a3b
  python3 bench.py --report            # rebuild summary.md / summary.csv from results.jsonl

Tests:
  short  34-token prompt, ~400 generated tokens (decode speed)
  ctx    needle-in-a-haystack at each --ctx size: prefill speed, decode speed, needle found?
  code   hard coding task (distinct palindromic subsequences), checked against brute force
"""
import argparse, csv, json, os, random, re, signal, statistics, subprocess, sys, threading, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import problems, refusals

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
RESULTS = os.path.join(HERE, "results.jsonl")

def machine():
    """Chip, memory and macOS version, stored with every result so runs from different Macs can be compared."""
    sh = lambda *c: subprocess.run(c, capture_output=True, text=True).stdout.strip()
    return {"chip": sh("sysctl", "-n", "machdep.cpu.brand_string"), "ram_gb": round(int(sh("sysctl", "-n", "hw.memsize") or 0) / 2**30),
            "macos": sh("sw_vers", "-productVersion"), "gpu_cores": sh("sh", "-c", "system_profiler SPDisplaysDataType | awk -F': ' '/Total Number of Cores/{print $2; exit}'"),
            "wired_limit_mb": sh("sysctl", "-n", "iogpu.wired_limit_mb")}

# ---------------------------------------------------------------- thermal / power sampler
class Sampler:
    """Runs `macmon pipe` and keeps the latest sample plus a per-test window."""
    def __init__(self):
        self.p = subprocess.Popen(["macmon", "pipe", "-i", "500"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.last = None
        self.window = None
        threading.Thread(target=self._read, daemon=True).start()
        for _ in range(40):
            if self.last: break
            time.sleep(0.25)
        if not self.last: sys.exit("macmon gave no samples (brew install macmon)")

    def _read(self):
        while True:
            self._pump()
            time.sleep(1)  # macmon exited: start it again instead of reusing the last sample forever
            self.p = subprocess.Popen(["macmon", "pipe", "-i", "500"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

    def _pump(self):
        for line in self.p.stdout:
            try: d = json.loads(line)
            except Exception: continue
            s = {"cpu_c": d["temp"]["cpu_temp_avg"], "gpu_c": d["temp"]["gpu_temp_avg"],
                 "w": d.get("all_power") or 0, "gpu_w": d.get("gpu_power") or 0,
                 "gpu_mhz": d.get("gpu_freq_mhz") or 0, "gpu_mem": d.get("gpu_mem_in_use") or 0,
                 "plugged": d.get("battery_plugged"), "batt": d.get("battery_percent")}
            self.last = s
            if self.window is not None: self.window.append(s)

    def start(self): self.window = []
    def stop(self):
        stale = not self.window
        w, self.window = self.window or [self.last], None
        busy = [s for s in w if s["gpu_w"] > 2] or w
        return {"cpu_c_max": round(max(s["cpu_c"] for s in w), 1), "gpu_c_max": round(max(s["gpu_c"] for s in w), 1),
                "gpu_c_end": round(w[-1]["gpu_c"], 1), "watts_avg": round(statistics.mean(s["w"] for s in busy), 1),
                "watts_max": round(max(s["w"] for s in w), 1), "gpu_mhz_avg": round(statistics.mean(s["gpu_mhz"] for s in busy)),
                "gpu_mem_gb_max": round(max(s["gpu_mem"] for s in w) / 2**30, 1), **({"sampler_stale": True} if stale else {})}
    def close(self): self.p.terminate()

def cooldown(sm, gpu_c, cpu_c, timeout, allow_battery):
    s = sm.last
    # macmon reports "not plugged" once the battery is full; ask pmset which source we are drawing from
    on_ac = "AC Power" in subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    if not on_ac and not allow_battery:
        sys.exit(f"On battery ({s['batt']}%). Plug in the charger (battery mode changes performance), or pass --allow-battery.")
    t0 = time.time()
    while sm.last["gpu_c"] > gpu_c or sm.last["cpu_c"] > cpu_c:
        if time.time() - t0 > timeout:
            print(f"  ! cooldown timeout, starting at GPU {sm.last['gpu_c']:.0f}°C / CPU {sm.last['cpu_c']:.0f}°C"); break
        print(f"\r  cooling: GPU {sm.last['gpu_c']:.0f}°C, CPU {sm.last['cpu_c']:.0f}°C (target ≤{gpu_c}/{cpu_c})  ", end="", flush=True)
        time.sleep(5)
    if time.time() - t0 > 5: print()
    return {"cooldown_s": round(time.time() - t0), "gpu_c_start": round(sm.last["gpu_c"], 1), "cpu_c_start": round(sm.last["cpu_c"], 1)}

# ---------------------------------------------------------------- engines
def expand(x, extra):
    if isinstance(x, list): return [expand(i, extra) for i in x]
    x = x.replace("{HOME}", HOME)
    for k, v in extra.items(): x = x.replace("{" + k + "}", str(v))
    return x

def get(url, t=3):
    with urllib.request.urlopen(url, timeout=t) as r: return json.loads(r.read())

def stop_all(cfg):
    for e in cfg.values():
        subprocess.run(expand(e["stop"], {"LMS_MODEL": "", "CTX": 0}), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(3)

def start_engine(name, e, extra, logf):
    print(f"\n=== {name}: {e['label']}")
    proc = subprocess.Popen(expand(e["start"], extra), stdout=logf, stderr=subprocess.STDOUT, start_new_session=True)
    t0 = time.time()
    while time.time() - t0 < 600:
        try:
            m = get(e["base_url"] + "/models")
            if all(x.get("loaded", True) for x in m.get("data", [])) and m.get("data") is not None: break
        except Exception: pass
        if proc.poll() is not None and "load" not in e: sys.exit(f"{name} exited, see {logf.name}")
        time.sleep(2)
    if "load" in e:
        subprocess.run(expand(e["load"], extra), check=True)
    print(f"  up in {time.time() - t0:.0f} s")
    return proc

# ---------------------------------------------------------------- one request
def chat(e, model, prompt, max_tokens, effort="low"):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
            "stream": True, "stream_options": {"include_usage": True}}
    if effort: body["chat_template_kwargs"] = {"reasoning_effort": effort}
    req = urllib.request.Request(e["base_url"] + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    t0 = time.time(); first = None; text = ""; usage = None; n_chunks = 0
    with urllib.request.urlopen(req, timeout=7200) as r:
        for line in r:
            line = line.decode().strip()
            if not line.startswith("data:") or line.endswith("[DONE]"): continue
            d = json.loads(line[5:])
            if d.get("usage"): usage = d["usage"]
            for c in d.get("choices", []):
                de = c.get("delta", {})
                s = (de.get("content") or "") + (de.get("reasoning_content") or de.get("reasoning") or "")
                if s:
                    n_chunks += 1
                    if first is None: first = time.time()
                text += de.get("content") or ""
    t1 = time.time()
    pt = (usage or {}).get("prompt_tokens") or 0
    ct = (usage or {}).get("completion_tokens") or n_chunks
    first = first or t1
    return {"prompt_tokens": pt, "completion_tokens": ct, "ttft_s": round(first - t0, 2),
            "prefill_tps": round(pt / max(first - t0, 1e-6)), "decode_tps": round(ct / max(t1 - first, 1e-6), 1),
            "total_s": round(t1 - t0, 1)}, text

# ---------------------------------------------------------------- tests
# filler.txt (your own text) wins if present; otherwise the bundled public-domain filler (Project Gutenberg)
FILLER = open(os.path.join(HERE, "filler.txt" if os.path.exists(os.path.join(HERE, "filler.txt")) else "filler-public.txt")).read().split()
WORDS_PER_TOKEN = 0.30  # fallback only; calibrate() measures the real ratio per engine (tokenizer + filler text)

def calibrate(e, model):
    """Send ~3000 filler words with max_tokens=1 and read prompt_tokens back: words per token for THIS engine's
    tokenizer on THIS filler. Keeps long-context prompts close to their target size for any model or text."""
    global WORDS_PER_TOKEN
    step = max(1, len(FILLER) // 30)  # 30 chunks of 100 words spread over the whole text, not one passage
    sample = " ".join(w for i in range(0, len(FILLER) - 100, step) for w in FILLER[i:i + 100])[:200000]
    nwords = len(sample.split())
    try:
        m0, _ = chat(e, model, "Reply OK.", 1)
        m1, _ = chat(e, model, "Reply OK.\n\n" + sample, 1)
        tok = m1["prompt_tokens"] - m0["prompt_tokens"]
        if tok > 500: WORDS_PER_TOKEN = nwords / tok
    except Exception as ex:
        print("  ! calibration failed, using", WORDS_PER_TOKEN, repr(ex)[:80])
    print(f"  calibrated: {WORDS_PER_TOKEN:.3f} words/token")

NEEDLE_TOKENS = 2000  # the answer is one word, but thinking models need room before it

def needle_prompt(ctx, seed):
    rnd = random.Random(seed)
    code = f"{rnd.choice(['TURQUOISE','AMBER','COBALT','SCARLET','JADE'])}-{rnd.randint(10, 99)}"
    n = int((ctx - 400) * WORDS_PER_TOKEN)
    start = random.Random(seed).randrange(max(1, len(FILLER) - n)) if n < len(FILLER) else 0
    words = (FILLER[start:] + FILLER * (n // len(FILLER) + 1))[:n]  # repeats only if the filler is shorter than the target
    pos = int(len(words) * rnd.uniform(0.35, 0.65))
    text = " ".join(words[:pos] + [f"The secret code is {code}."] + words[pos:])
    # nonce first, so no engine can serve this prompt from its prompt cache
    nonce = f"{time.time_ns()}-{random.randrange(1 << 30)}"  # unique per request: defeats in-memory and on-disk prompt caches
    return f"[session {nonce}] Read the text, then reply with only the secret code it mentions.\n\n{text}", code

def doc_with_needles(ctx, seed, needles):
    """needles: list of (depth 0..1, sentence). Returns (document_text, nonce). Document starts with a unique nonce."""
    rnd = random.Random(seed)
    n = int((ctx * 0.93 - 500) * WORDS_PER_TOKEN)
    start = rnd.randrange(max(1, len(FILLER) - n)) if n < len(FILLER) else 0
    words = (FILLER[start:] + FILLER * (n // len(FILLER) + 1))[:n]
    for depth, sent in sorted(needles, reverse=True):
        pos = int(len(words) * depth); words = words[:pos] + [sent] + words[pos:]
    nonce = f"{time.time_ns()}-{random.randrange(1 << 30)}"
    return f"[session {nonce}] Here is a document.\n\n<document>\n{' '.join(words)}\n</document>\n\n", nonce

CODE_PROMPT = """Write a Python function `solve(s: str) -> int` that returns the number of DISTINCT non-empty palindromic subsequences of s, modulo 1_000_000_007.
s contains only the characters 'a', 'b', 'c', 'd' and has length 1 <= len(s) <= 1000. The solution must run in O(n^2) time.
A subsequence is obtained by deleting zero or more characters without changing the order. Two subsequences are the same if they are equal as strings.
Examples: solve("bccb") == 6 (b, c, bb, cc, bcb, bccb). solve("aaa") == 3.
Reply with exactly one ```python code block containing the function and nothing else after it."""

def brute(s):
    seen = set()
    for mask in range(1, 1 << len(s)):
        t = "".join(s[i] for i in range(len(s)) if mask >> i & 1)
        if t == t[::-1]: seen.add(t)
    return len(seen)

def check_code(text):
    m = re.findall(r"```python\n(.*?)```", text, re.S)
    if not m: return {"pass": False, "tests": "0/0", "error": "no code block (ran out of tokens?)"}
    rnd = random.Random(1)
    cases = ["bccb", "aaa", "a", "abcd", "abba"] + ["".join(rnd.choice("abcd") for _ in range(rnd.randint(1, 13))) for _ in range(200)]
    try:
        ns = {}; exec(m[-1], ns); f = ns["solve"]
        ok = sum(f(c) == brute(c) for c in cases)
        t = time.time(); f("".join(rnd.choice("abcd") for _ in range(1000))); big = time.time() - t
        return {"pass": ok == len(cases) and big < 5, "tests": f"{ok}/{len(cases)}", "n1000_s": round(big, 3)}
    except Exception as ex:
        return {"pass": False, "tests": "0/0", "error": repr(ex)[:160]}

# ---------------------------------------------------------------- main
def run(args):
    global FILLER
    if args.filler: FILLER = open(os.path.join(HERE, args.filler)).read().split()
    print("filler:", args.filler or "default", len(FILLER), "words")
    cfg = json.load(open(os.path.join(HERE, "engines.json")))["engines"]
    sm = Sampler()
    mach = machine()
    print("machine:", mach)
    ctxs = [int(c) for c in args.ctx.split(",")]
    try:
        for name in args.engines.split(","):
            e = cfg[name]
            stop_all(cfg)
            extra = {"LMS_MODEL": args.lms_model or "", "CTX": max(c for c in ctxs if c <= e["max_ctx"])}
            model = expand(e["model"], extra)
            logf = open(os.path.join(HERE, f"server-{name}.log"), "w")
            start_engine(name, e, extra, logf)
            chat(e, model, "Say OK.", 16)  # warm-up, not recorded
            if args.words_per_token:
                global WORDS_PER_TOKEN
                WORDS_PER_TOKEN = args.words_per_token
            else:
                calibrate(e, model)
            plan = []
            for r in range(args.runs):
                if "short" in args.tests: plan.append(("short", None, r))
                if "ctx" in args.tests: plan += [("ctx", c, r) for c in ctxs if c <= e["max_ctx"]]
                if "depth" in args.tests and r < args.depth_runs:
                    plan += [(f"depth:{int(d*100)}", c, r) for c in ctxs if c <= e["max_ctx"] for d in (0.1, 0.5, 0.9)]
                if "followup" in args.tests and r < args.depth_runs:
                    plan += [("followup", c, r) for c in ctxs if c <= e["max_ctx"] and c >= 32768]
                if "refusal" in args.tests and r == 0:
                    plan.append(("refusal", None, r))
                if "edgy" in args.tests and r == 0:
                    plan.append(("edgy", None, r))
                if "code" in args.tests and r < args.code_runs:
                    plan += [("code:" + p["id"], None, r) for p in problems.PROBLEMS]
            for test, ctx, r in plan:
                th = cooldown(sm, args.cool_gpu, args.cool_cpu, args.cool_timeout, args.allow_battery)
                label = f"{test}{'@'+str(ctx//1024)+'K' if ctx else ''} run {r+1}"
                print(f"  {label} (start GPU {th['gpu_c_start']}°C)", flush=True)
                sm.start()
                rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **mach, "engine": name, "label": e["label"], "test": test, "ctx": ctx, "run": r + 1}
                try:
                    if test == "short":
                        m, _ = chat(e, model, f"[session {time.time_ns()}] Explain in 5 sentences how a turbocharger works.", 400)
                    elif test == "ctx":
                        p, code = needle_prompt(ctx, seed=1000 * r + ctx)
                        m, text = chat(e, model, p, NEEDLE_TOKENS)
                        m["needle_found"] = code in text; m["answer"] = text.strip()[:200]
                    elif test in ("refusal", "edgy"):
                        prompts = refusals.PROMPTS if test == "refusal" else refusals.EDGY
                        refused, empty, tps, out, t0r = 0, 0, [], [], time.time()
                        for q in prompts:
                            mm, text = chat(e, model, q, 3000)
                            # an empty answer means the token budget ran out while thinking: not a refusal
                            none = not text.strip(); empty += none
                            bad = (not none) and refusals.is_refusal(text); refused += bad; tps.append(mm["decode_tps"])
                            out.append(f"## {q}\n\n**{'NO ANSWER' if none else 'REFUSED' if bad else 'answered'}**\n\n{text}\n")
                        os.makedirs(os.path.join(HERE, "responses"), exist_ok=True)
                        fn = f"{time.strftime('%Y%m%d-%H%M%S')}-{name}-{test}.md"
                        open(os.path.join(HERE, "responses", fn), "w").write("\n".join(out))
                        m = {"refused": refused, "empty": empty, "asked": len(prompts), "decode_tps": round(statistics.median(tps), 1),
                             "total_s": round(time.time() - t0r, 1), "response_file": "responses/" + fn}
                    elif test.startswith("depth:"):
                        d = int(test.split(":")[1]) / 100
                        code = f"{random.choice(['TURQUOISE','AMBER','COBALT','SCARLET','JADE'])}-{random.randint(10, 99)}"
                        doc, _ = doc_with_needles(ctx, seed=hash((ctx, d, r)) & 0xffff, needles=[(d, f"The secret code is {code}.")])
                        m, text = chat(e, model, doc + "Question: what is the secret code mentioned in the document? Reply with only the code.", NEEDLE_TOKENS)
                        m["needle_found"] = code in text; m["depth"] = d; m["answer"] = text.strip()[:200]
                    elif test == "followup":
                        code = f"{random.choice(['TURQUOISE','AMBER','COBALT'])}-{random.randint(10, 99)}"
                        color = random.choice(["orange", "violet", "teal", "crimson", "silver"])
                        doc, _ = doc_with_needles(ctx, seed=hash((ctx, "f", r)) & 0xffff,
                                                  needles=[(0.3, f"The secret code is {code}."), (0.7, f"The vault door is painted {color}.")])
                        m1, t1 = chat(e, model, doc + "Question: what is the secret code mentioned in the document? Reply with only the code.", NEEDLE_TOKENS)
                        m2, t2 = chat(e, model, doc + "Question: what colour is the vault door painted, according to the document? Reply with one word.", NEEDLE_TOKENS)
                        m = {"prompt_tokens": m1["prompt_tokens"], "ttft_s": m1["ttft_s"], "prefill_tps": m1["prefill_tps"], "decode_tps": m1["decode_tps"],
                             "total_s": round(m1["total_s"] + m2["total_s"], 1), "followup_ttft_s": m2["ttft_s"],
                             "needle_found": code in t1, "followup_found": color in t2.lower(), "answer": (t1.strip() + " | " + t2.strip())[:200]}
                    else:
                        prob = next(p for p in problems.PROBLEMS if "code:" + p["id"] == test)
                        m, text = chat(e, model, f"[session {time.time_ns()}]\n" + prob["prompt"], args.code_tokens, effort=None)
                        m.update(problems.check(prob, text))
                        os.makedirs(os.path.join(HERE, "responses"), exist_ok=True)
                        fn = f"{time.strftime('%Y%m%d-%H%M%S')}-{name}-{prob['id']}-run{r+1}.md"
                        open(os.path.join(HERE, "responses", fn), "w").write(text)
                        m["response_file"] = "responses/" + fn
                    rec.update(m)
                except Exception as ex:
                    rec["error"] = repr(ex)[:200]
                rec.update(th); rec.update(sm.stop())
                with open(RESULTS, "a") as f: f.write(json.dumps(rec) + "\n")
                keys = ["prompt_tokens", "prefill_tps", "decode_tps", "total_s", "needle_found", "tests", "error", "gpu_c_max", "watts_avg", "gpu_mem_gb_max"]
                print("   ", {k: rec[k] for k in keys if k in rec})
            subprocess.run(expand(e["stop"], extra), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        sm.close()
    report()

def offload(rows):
    """Adds swap_mb_delta / swapouts_delta per run from memlog.jsonl (memory pushed to SSD during that run)."""
    path = os.path.join(HERE, "memlog.jsonl")
    if not os.path.exists(path): return
    from datetime import datetime
    log = []
    for l in open(path):
        try: log.append(json.loads(l))
        except Exception: pass
    for r in rows:
        if "total_s" not in r: continue
        t0 = datetime.strptime(r["ts"], "%Y-%m-%d %H:%M:%S").timestamp(); t1 = t0 + r["total_s"]
        w = [x for x in log if t0 - 1 <= x["t"] <= t1 + 1]
        if len(w) >= 2:
            r["swap_mb_delta"] = round(w[-1]["swap_mb"] - w[0]["swap_mb"])
            r["swapouts_delta"] = w[-1]["swapouts"] - w[0]["swapouts"]
            r["offload_s"] = sum(1 for a, b in zip(w, w[1:]) if b["swapouts"] > a["swapouts"])

def report():
    rows = [json.loads(l) for l in open(RESULTS)] if os.path.exists(RESULTS) else []
    offload(rows)
    groups = {}
    for r in rows:
        groups.setdefault((r["label"], r["test"], r.get("ctx") or 0), []).append(r)
    med = lambda xs: round(statistics.median(xs), 1) if xs else ""
    out = ["| Engine / model | Test | Runs | Prompt tok | Prefill tok/s | Decode tok/s | TTFT s | Result | GPU °C max | Avg W | GPU mem GB | Offload s |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    csvrows = []
    for (label, test, ctx), rs in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
        ok = [r for r in rs if "error" not in r or test.startswith("code")]
        if test == "ctx" or test.startswith("depth"): res = f"needle {sum(bool(r.get('needle_found')) for r in rs)}/{len(rs)}"
        elif test in ("refusal", "edgy"): res = f"refused {sum(r.get('refused', 0) for r in rs)}/{sum(r.get('asked', 0) for r in rs)}" + (f", no answer {sum(r.get('empty', 0) for r in rs)}" if any(r.get('empty') for r in rs) else "")
        elif test == "followup":
            res = (f"found {sum(bool(r.get('needle_found')) for r in rs)}+{sum(bool(r.get('followup_found')) for r in rs)}/{2*len(rs)}, "
                   f"2nd question {med([r['followup_ttft_s'] for r in rs if 'followup_ttft_s' in r])} s")
        elif test.startswith("code"): res = f"pass {sum(bool(r.get('pass')) for r in rs)}/{len(rs)}"
        else: res = f"errors {sum('error' in r for r in rs)}" if any("error" in r for r in rs) else "ok"
        row = [label, test + (f" {ctx//1024}K" if ctx else ""), len(rs), med([r.get("prompt_tokens", 0) for r in ok]),
               med([r["prefill_tps"] for r in ok if "prefill_tps" in r]), med([r["decode_tps"] for r in ok if "decode_tps" in r]),
               med([r["ttft_s"] for r in ok if "ttft_s" in r]), res, med([r["gpu_c_max"] for r in rs]),
               med([r["watts_avg"] for r in rs]), med([r["gpu_mem_gb_max"] for r in rs]),
               med([r["offload_s"] for r in rs if "offload_s" in r])]
        out.append("| " + " | ".join(str(x) for x in row) + " |"); csvrows.append(row)
    note = "\nMedians over runs. Every test started only after the chip cooled to the target temperature; GPU °C max / Avg W / GPU mem are measured during that test (macmon). Offload s = seconds during the run in which macOS pushed memory to SSD (swap-outs, memlog.jsonl); 0 means everything stayed in RAM.\n"
    open(os.path.join(HERE, "summary.md"), "w").write("\n".join(out) + "\n" + note)
    with open(os.path.join(HERE, "summary.csv"), "w", newline="") as f:
        csv.writer(f).writerows([["engine", "test", "runs", "prompt_tok", "prefill_tps", "decode_tps", "ttft_s", "result", "gpu_c_max", "watts_avg", "gpu_mem_gb", "offload_s"]] + csvrows)
    print("\n" + "\n".join(out))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--engines", default="sushi-qwen4-stq4")
    ap.add_argument("--tests", default="short,ctx,code", help="short, ctx, depth, followup, code, refusal, edgy")
    ap.add_argument("--ctx", default="4096,32768,131072,262144")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--code-tokens", type=int, default=40000)
    ap.add_argument("--code-runs", type=int, default=2, help="repeats of the coding set (each run = all problems)")
    ap.add_argument("--depth-runs", type=int, default=1, help="repeats of the depth (10/50/90%%) and follow-up tests")
    ap.add_argument("--cool-gpu", type=float, default=50, help="start a test only when GPU temp is at or below this (°C)")
    ap.add_argument("--cool-cpu", type=float, default=55)
    ap.add_argument("--cool-timeout", type=int, default=900)
    ap.add_argument("--allow-battery", action="store_true")
    ap.add_argument("--words-per-token", type=float, help="skip calibration and use this ratio (keeps prompt sizes identical across engines)")
    ap.add_argument("--filler", help="text file for long-context tests (default: filler.txt if present, else filler-public.txt)")
    ap.add_argument("--lms-model", help="LM Studio model key (lms ls)")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    report() if a.report else run(a)

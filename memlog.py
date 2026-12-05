#!/usr/bin/env python3
"""Logs memory offload signals once a second to memlog.jsonl: swap used, pageouts / swapouts since boot
(deltas = memory pushed to SSD), free/compressed pages. Runs alongside the benchmark."""
import json, re, subprocess, time
def vm():
    out = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
    ps = int(re.search(r"page size of (\d+)", out).group(1))
    v = {k.strip().lower().replace(" ", "_").replace('"', ''): int(n) for k, n in re.findall(r'^(.+?):\s+(\d+)\.', out, re.M)}
    return ps, v
def swap():
    s = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
    m = re.search(r"used = ([\d.]+)M", s); return float(m.group(1)) if m else 0.0
with open("memlog.jsonl", "a") as f:
    while True:
        ps, v = vm()
        f.write(json.dumps({"t": time.time(), "swap_mb": swap(), "pageouts": v.get("pageouts", 0), "swapouts": v.get("swapouts", 0),
                            "compressed_gb": round(v.get("pages_occupied_by_compressor", 0) * ps / 2**30, 2),
                            "free_gb": round(v.get("pages_free", 0) * ps / 2**30, 2)}) + "\n"); f.flush()
        time.sleep(1)

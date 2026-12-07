# Does It Mac? — local AI benchmark

The test harness behind the **Does It Mac?** videos: how fast, how hot, and how *correct* a local LLM is on an Apple Silicon Mac, measured the same way every time. Run it on your own Mac and compare.

What it does differently from a plain tokens-per-second test:

- **Thermal control.** Every test starts only after the chip has cooled down (default GPU ≤ 50 °C, CPU ≤ 55 °C, read with [macmon](https://github.com/vladkens/macmon), no sudo). Back-to-back runs on a laptop otherwise get slower as it heats up, and results stop meaning anything.
- **Heat, power and memory per test.** Peak GPU/CPU temperature, average watts, GPU frequency and GPU memory are recorded for every single run.
- **Memory offload.** A logger records whether macOS pushed memory to the SSD (swap-outs) during each run. `Offload s = 0` means the model stayed in RAM.
- **Correctness, not just speed.**
  - *Needle test*: a code is hidden in the middle of a 4K / 32K / 128K / 256K-token document; did the model find it?
  - *Depth test*: the same code at 10 %, 50 % and 90 % of the document, question at the end (does it lose the middle?).
  - *Follow-up test*: two questions about the same long document; the second shows how much a prompt cache saves you.
  - *Coding set*: 6 problems (1 hard, 5 medium), each checked against brute-force reference solutions on 1,038 tests plus a large timed input.
- **No prompt-cache tricks.** Every request starts with a unique string, so no engine can answer from an in-memory or on-disk prompt cache.
- **Plugged in only.** It refuses to start on battery (battery mode changes performance) unless you pass `--allow-battery`.
- **Machine info** (chip, RAM, GPU cores, macOS, GPU wired limit) is saved with every result.
- **Video-ready charts** (1920×1080 PNG) and temperature/power curves.

Any engine with an OpenAI-compatible API works: sushi, mlx_lm, llama.cpp, LM Studio, Ollama, oMLX…

## Setup

```bash
brew install macmon
git clone https://github.com/VS-57/doesitmac-llm-bench && cd doesitmac-llm-bench
cp engines.example.json engines.json   # then edit model paths
pip3 install pillow                     # only for charts
```

## Run

```bash
# keep the memory logger running in another terminal (optional, for the Offload column)
python3 memlog.py

# one engine, everything, 3 runs each (coding set 2 runs)
python3 bench.py --engines sushi

# several engines in a row, only speed + long context
python3 bench.py --engines sushi,llamacpp,mlx --tests short,ctx --ctx 4096,32768,131072

# LM Studio: pick the model key from `lms ls`
python3 bench.py --engines lmstudio --lms-model qwen4-35b-a3b

# rebuild the tables from results.jsonl
python3 bench.py --report
```

Tests (`--tests`): `short`, `ctx`, `depth`, `followup`, `code`, `refusal` (harmless questions models often refuse), `edgy` (legal but borderline questions). Prompt sizes are calibrated per engine at start-up (words per token for that tokenizer and text).

Useful flags: `--filler my-text.txt`, `--depth-runs 1`, `--runs 3`, `--code-runs 2`, `--code-tokens 40000`, `--cool-gpu 50`, `--cool-cpu 55`, `--cool-timeout 900`.

A full run of one large model takes 1–2 hours, mostly waiting for the chip to cool. Close other apps; don't use the Mac meanwhile.

## Output

- `results.jsonl` — one line per run (all metrics + machine info)
- `summary.md` / `summary.csv` — medians per engine and test
- `charts/` — from `chart.py` and `curve.py`:

```bash
python3 chart.py --test short --metric decode_tps --title "Generation speed" --unit "tok/s"
python3 chart.py --test ctx --ctx 262144 --metric ttft_s --title "Time to read a 256K-token document" --unit s --lower-better --no-verdict
python3 chart.py --test short --metric gpu_mem_gb_max --title "GPU memory" --unit GB --lower-better --no-verdict
python3 chart.py --code --title "Coding set: problems solved"
python3 lines.py --metric ttft_s --title "Waiting time vs document size" --unit seconds
python3 lines.py --metric decode_tps --title "Writing speed vs document size" --unit tok/s
# needs thermal.jsonl: run `macmon pipe -i 500 >> thermal.jsonl` during the benchmark
python3 curve.py --engine sushi --test ctx --ctx 262144 --run 1 --title "256K document: heat and power"
```

## Metrics

| Column | Meaning |
|---|---|
| Prefill tok/s | Prompt tokens ÷ time to first token (how fast it reads) |
| Decode tok/s | Generated tokens ÷ generation time (how fast it writes) |
| TTFT s | Time to first token |
| needle x/y | Hidden code found in x of y runs |
| pass x/y | Coding problem solved (all tests + time limit) in x of y runs |
| GPU °C max / Avg W | During that run (macmon) |
| GPU mem GB | Peak GPU memory in use during that run |
| Offload s | Seconds during the run in which macOS swapped memory to SSD |

The long-context document is public-domain text from Project Gutenberg (`filler-public.txt`). Prompt sizes are approximate; the real token count is in the results.

## Published results

`published/video1-qwen4-35b-m5pro.jsonl`: every run behind the video "Qwen 4 35B on Mac: Stop Using LM Studio? 5 Apps Tested" (MacBook Pro M5 Pro, 48 GB, plugged in, High Power Mode, chip cooled to 50 °C before every run). Same model, Qwen4-35B-A3B at 4-bit, in five apps. Medians:

| App | Speed | Read 256K tokens | GPU memory at 256K | Coding (6 problems × 4 runs) |
|---|---|---|---|---|
| oMLX 0.8.5+ (mlx-community oQ4e, MTP) | 97 tok/s | 127 s | 36.5 GB | 19 / 24 |
| sushi 1.9.2 (STQ-4bpw, MTP) | 87 tok/s | 146 s | 25.0 GB | 17 / 24 |
| mlx_lm (mlx-community 4-bit) | 69 tok/s | 283 s | 36.6 GB, out of memory on the second 256K prompt (3 of 3 sessions) | 15 / 24 |
| llama.cpp 1.1.1 (Unsloth UD-Q4_K_M) | 56 tok/s | 284 s | 28.9 GB | 18 / 24 |
| LM Studio (llama.cpp runtime 2.86, same GGUF) | 55.5 tok/s | 286 s | 29.2 GB | 18 / 24 |

Every app found the hidden code at every prompt size. Coding differences between the top four are within noise. The numbers are from runs without screen recording. Model answers are not included in the file, only the measurements.

## Share your results

Open an issue with your `summary.md`, your Mac (chip, RAM) and engine versions. Results from other Macs may end up in a video, credited.

## License

MIT. Gutenberg texts are public domain.

#!/bin/bash
# Overnight queue: one bench.py per engine so a failure never stops the rest. Thermal cooldown is inside bench.py.
cd ~/llm-bench
pgrep -f "macmon pipe" >/dev/null || (nohup sh -c 'macmon pipe -i 500 >> thermal.jsonl' >/dev/null 2>&1 &)
pgrep -f memlog.py >/dev/null || (nohup python3 memlog.py >/dev/null 2>&1 &)
run(){ name=$1; shift; echo "=== $(date '+%H:%M') $name $*" >> overnight.log
  python3 -u bench.py --engines "$name" "$@" >> "run-$name.log" 2>&1; echo "    exit=$? $(date '+%H:%M')" >> overnight.log
  ~/.lmstudio/bin/lms unload --all >/dev/null 2>&1; pkill -f "sushi --model"; pkill -f mlx_lm.server; pkill -f llama-server; sleep 5; }
# Video 1: Qwen4 on the other engines (sushi already has 3 runs)
run mlx-qwen4-4bit            --tests short,ctx,code --runs 2 --code-runs 1 --words-per-token 0.30
run llamacpp-qwen4-q4km       --tests short,ctx,code --runs 2 --code-runs 1 --words-per-token 0.30
run lmstudio-qwen4-gguf       --tests short,ctx,code --runs 2 --code-runs 1 --words-per-token 0.30
run lmstudio-qwen4-mlx        --tests short,ctx      --runs 2 --words-per-token 0.30
run llamacpp-qwen4-q4km-mtp   --tests short,ctx      --runs 2 --ctx 4096,32768 --words-per-token 0.30
run lmstudio-qwen4-gguf-mtp   --tests short,ctx      --runs 2 --ctx 4096,32768 --words-per-token 0.30
~/.lmstudio/bin/lms server stop >/dev/null 2>&1
# Video 3: other models
run llamacpp-gemma4-26b-qat       --tests short,ctx,code --runs 2 --code-runs 1 --words-per-token 0.30
run llamacpp-gptoss-20b           --tests short,ctx,code --runs 2 --code-runs 1 --words-per-token 0.30
run llamacpp-inkling2mini-dspark  --tests short,ctx,code --runs 2 --code-runs 1 --words-per-token 0.30
# Context depth + follow-up question (public filler)
run sushi-qwen4-stq4          --tests depth,followup --filler filler-public.txt
run llamacpp-qwen4-q4km       --tests depth,followup --filler filler-public.txt --ctx 4096,32768,131072
run llamacpp-gemma4-26b-qat   --tests depth,followup --filler filler-public.txt
# Slow dense model last, smaller budgets (11 tok/s)
run llamacpp-qwen38-27b       --tests short,ctx,code --runs 1 --code-runs 1 --ctx 4096,32768 --code-tokens 12000 --words-per-token 0.30
run sushi-qwen4-stq4-loop3    --tests short,code --runs 2 --code-runs 1
# Video 2: refusal baseline on the original, then uncensored versions: download -> test -> delete
run sushi-qwen4-stq4          --tests refusal --runs 1
run llamacpp-qwen4-q4km       --tests refusal --runs 1
unc(){ key=$1; repo=$2; file=$3; dir=$4; d=~/.lmstudio/models/_bench-tmp/$dir
  free=$(df -g ~ | tail -1 | awk '{print $4}'); if [ "$free" -lt 50 ]; then echo "=== skip $key: only ${free}G free" >> overnight.log; return; fi
  echo "=== $(date '+%H:%M') download $repo $file" >> overnight.log
  HF_HUB_DISABLE_XET=1 ~/.local/bin/hf download "$repo" "$file" --local-dir "$d" >> "dl-$key.log" 2>&1 || { echo "    download failed" >> overnight.log; rm -rf "$d"; return; }
  run "$key" --tests short,refusal,code --runs 2 --code-runs 1
  rm -rf "$d"; echo "    deleted $d" >> overnight.log; }
unc unc-openuncensored OpenUncensored/Qwen4-35B-A3B-Uncensored-GGUF Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf openunc
unc unc-atomicchat     AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF     Qwen4-35B-A3B-Uncensored-AD-IQ4_XS.gguf atomic
unc unc-heretic        synthetic0x/Qwen4-35B-A3B-Heretic-GGUF       Qwen4-35B-A3B-Heretic-Q4_K_M.gguf     heretic
echo "=== DONE $(date '+%H:%M')" >> overnight.log
python3 bench.py --report > /dev/null 2>&1

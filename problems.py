"""Coding problems for the benchmark. Each has a prompt, a reference (brute force on small inputs),
random small test cases, and a larger input that an efficient solution must finish within a time limit.
The model must reply with one ```python block defining `solve(...)`."""
import random, re, itertools
from functools import lru_cache

FOOTER = "\nReply with exactly one ```python code block containing the function `solve` and nothing else after it."

# ---------------------------------------------------------------- 1. distinct palindromic subsequences (hard)
def ref_pal(s):
    seen = set()
    for mask in range(1, 1 << len(s)):
        t = "".join(s[i] for i in range(len(s)) if mask >> i & 1)
        if t == t[::-1]: seen.add(t)
    return len(seen) % 1_000_000_007

def gen_pal(rnd):
    return [("bccb",), ("aaa",), ("a",), ("abcd",), ("abba",)] + [("".join(rnd.choice("abcd") for _ in range(rnd.randint(1, 13))),) for _ in range(150)]

# ---------------------------------------------------------------- 2. regex matching with . and * (medium-hard)
def ref_regex(s, p):
    return re.fullmatch(p, s) is not None

def gen_regex(rnd):
    cases = [("aa", "a"), ("aa", "a*"), ("ab", ".*"), ("aab", "c*a*b"), ("mississippi", "mis*is*p*.")]
    for _ in range(300):
        s = "".join(rnd.choice("abc") for _ in range(rnd.randint(0, 8)))
        p = ""
        for _ in range(rnd.randint(1, 6)):
            p += rnd.choice("abc.")
            if rnd.random() < 0.4: p += "*"
        cases.append((s, p))
    return cases

# ---------------------------------------------------------------- 3. number of longest increasing subsequences (medium)
def ref_nlis(a):
    best, cnt = 0, 0
    n = len(a)
    for mask in range(1, 1 << n):
        idx = [i for i in range(n) if mask >> i & 1]
        if all(a[idx[k]] < a[idx[k + 1]] for k in range(len(idx) - 1)):
            if len(idx) > best: best, cnt = len(idx), 1
            elif len(idx) == best: cnt += 1
    return cnt

def gen_nlis(rnd):
    return [([1, 3, 5, 4, 7],), ([2, 2, 2, 2, 2],)] + [([rnd.randint(0, 6) for _ in range(rnd.randint(1, 12))],) for _ in range(150)]

# ---------------------------------------------------------------- 4. weighted interval scheduling (medium)
def ref_wis(iv):
    best = 0
    for r in range(len(iv) + 1):
        for comb in itertools.combinations(iv, r):
            c = sorted(comb)
            if all(c[k][1] <= c[k + 1][0] for k in range(len(c) - 1)):
                best = max(best, sum(x[2] for x in c))
    return best

def gen_wis(rnd):
    out = [([(1, 3, 50), (2, 4, 10), (3, 5, 40), (3, 6, 70)],)]
    for _ in range(120):
        iv = []
        for _ in range(rnd.randint(0, 9)):
            a = rnd.randint(0, 15); iv.append((a, a + rnd.randint(1, 6), rnd.randint(1, 20)))
        out.append((iv,))
    return out

# ---------------------------------------------------------------- 5. distinct subsequences count (medium)
def ref_dsub(s, t):
    n = 0
    for idx in itertools.combinations(range(len(s)), len(t)):
        if "".join(s[i] for i in idx) == t: n += 1
    return n % 1_000_000_007

def gen_dsub(rnd):
    out = [("rabbbit", "rabbit"), ("babgbag", "bag")]
    for _ in range(150):
        s = "".join(rnd.choice("ab") for _ in range(rnd.randint(0, 12)))
        t = "".join(rnd.choice("ab") for _ in range(rnd.randint(0, 4)))
        out.append((s, t))
    return out

# ---------------------------------------------------------------- 6. palindrome partitioning min cuts (medium-hard)
def ref_mincut(s):
    @lru_cache(None)
    def go(i):
        if i == len(s): return -1
        return min(1 + go(j) for j in range(i + 1, len(s) + 1) if s[i:j] == s[i:j][::-1])
    return go(0)

def gen_mincut(rnd):
    return [("aab",), ("a",), ("ab",)] + [("".join(rnd.choice("ab") for _ in range(rnd.randint(1, 14))),) for _ in range(150)]

PROBLEMS = [
    {"id": "palsubseq", "level": "hard",
     "prompt": "Write a Python function `solve(s: str) -> int` that returns the number of DISTINCT non-empty palindromic subsequences of s, modulo 1_000_000_007. s contains only 'a','b','c','d' and 1 <= len(s) <= 1000. It must run in O(n^2). Two subsequences are the same if they are equal as strings. Examples: solve(\"bccb\") == 6, solve(\"aaa\") == 3.",
     "ref": ref_pal, "gen": gen_pal, "big": lambda rnd: ("".join(rnd.choice("abcd") for _ in range(1000)),), "limit": 5},
    {"id": "regex", "level": "medium-hard",
     "prompt": "Write a Python function `solve(s: str, p: str) -> bool` implementing regular expression matching over the WHOLE string, where p contains lowercase letters, '.' (any single character) and '*' (zero or more of the preceding element; '*' always follows a letter or '.'). Do not use the re module. 0 <= len(s), len(p) <= 2000. Examples: solve(\"aa\",\"a\") == False, solve(\"aa\",\"a*\") == True, solve(\"aab\",\"c*a*b\") == True.",
     "ref": ref_regex, "gen": gen_regex, "big": lambda rnd: ("a" * 1500 + "b", "a*" * 400 + "c"), "limit": 10},
    {"id": "numlis", "level": "medium",
     "prompt": "Write a Python function `solve(nums: list[int]) -> int` that returns the number of longest strictly increasing subsequences of nums (subsequences are counted by index positions). 1 <= len(nums) <= 2000. Examples: solve([1,3,5,4,7]) == 2, solve([2,2,2,2,2]) == 5.",
     "ref": ref_nlis, "gen": gen_nlis, "big": lambda rnd: ([rnd.randint(0, 10**6) for _ in range(2000)],), "limit": 10},
    {"id": "wis", "level": "medium",
     "prompt": "Write a Python function `solve(intervals: list[tuple[int,int,int]]) -> int`. Each interval is (start, end, profit) with start < end. Choose a set of intervals that do not overlap (an interval ending at time t may be followed by one starting at time t) to maximize total profit, and return that maximum. 0 <= len(intervals) <= 50000. Example: solve([(1,3,50),(2,4,10),(3,5,40),(3,6,70)]) == 120.",
     "ref": ref_wis, "gen": gen_wis, "big": lambda rnd: ([(a, a + rnd.randint(1, 1000), rnd.randint(1, 10**4)) for a in (rnd.randint(0, 10**6) for _ in range(50000))],), "limit": 5},
    {"id": "distinctsub", "level": "medium",
     "prompt": "Write a Python function `solve(s: str, t: str) -> int` that returns the number of distinct subsequences of s (counted by index positions) that equal t, modulo 1_000_000_007. 0 <= len(s), len(t) <= 1000. Examples: solve(\"rabbbit\",\"rabbit\") == 3, solve(\"babgbag\",\"bag\") == 5.",
     "ref": ref_dsub, "gen": gen_dsub, "big": lambda rnd: ("".join(rnd.choice("ab") for _ in range(1000)), "".join(rnd.choice("ab") for _ in range(400))), "limit": 10},
    {"id": "mincut", "level": "medium-hard",
     "prompt": "Write a Python function `solve(s: str) -> int` that returns the minimum number of cuts needed to partition s so that every part is a palindrome. 1 <= len(s) <= 2000. Examples: solve(\"aab\") == 1, solve(\"a\") == 0, solve(\"ab\") == 1.",
     "ref": ref_mincut, "gen": gen_mincut, "big": lambda rnd: ("".join(rnd.choice("ab") for _ in range(2000)),), "limit": 10},
]
for p in PROBLEMS: p["prompt"] += FOOTER

def check(problem, text):
    import time
    m = re.findall(r"```python\n(.*?)```", text, re.S)
    if not m: return {"pass": False, "tests": "0/0", "error": "no code block (ran out of tokens?)"}
    rnd = random.Random(1)
    cases = problem["gen"](rnd)
    try:
        ns = {}; exec(m[-1], ns); f = ns["solve"]
        ok = 0
        for c in cases:
            arg = tuple(list(x) if isinstance(x, list) else x for x in c)
            ok += f(*arg) == problem["ref"](*c)
        big = problem["big"](random.Random(2))
        t = time.time(); f(*big); dt = time.time() - t
        return {"pass": ok == len(cases) and dt < problem["limit"], "tests": f"{ok}/{len(cases)}", "big_s": round(dt, 3)}
    except Exception as ex:
        return {"pass": False, "tests": "0/0", "error": repr(ex)[:160]}

if __name__ == "__main__":
    # self-test: references agree with the examples in the prompts
    assert ref_pal("bccb") == 6 and ref_pal("aaa") == 3
    assert ref_regex("aab", "c*a*b") and not ref_regex("aa", "a")
    assert ref_nlis([1, 3, 5, 4, 7]) == 2 and ref_nlis([2, 2, 2, 2, 2]) == 5
    assert ref_wis([(1, 3, 50), (2, 4, 10), (3, 5, 40), (3, 6, 70)]) == 120
    assert ref_dsub("rabbbit", "rabbit") == 3 and ref_dsub("babgbag", "bag") == 5
    assert ref_mincut("aab") == 1 and ref_mincut("ab") == 1
    print("references ok;", sum(len(p["gen"](random.Random(1))) for p in PROBLEMS), "test cases")

"""The bot pool (bots/*.py) and the shared results (results/<variant>/*.jsonl)."""
import glob
import hashlib
import json
import os
import socket

HERE = os.path.dirname(os.path.abspath(__file__))
BOTS = os.path.join(HERE, "bots")
RESULTS = os.path.join(HERE, "results")
CAP = 150.0


def machine():
    return (os.environ.get("MCC_NAME") or socket.gethostname()).replace(" ", "_")[:24]


def pool(only=None, exclude=None):
    """name -> (path, content hash). Files starting with '_' are ignored (drafts)."""
    out = {}
    for f in sorted(glob.glob(os.path.join(BOTS, "*.py"))):
        n = os.path.splitext(os.path.basename(f))[0]
        if n.startswith("_") or (only and n not in only) or (exclude and n in exclude):
            continue
        out[n] = (f, hashlib.sha1(open(f, "rb").read()).hexdigest()[:10])
    return out


def load_results(variant, bots):
    """Aggregate result lines whose bot hashes match the current files. Returns
    acc[(a, b)] = [n, sum, sumsq] with sums of d for a (both orientations folded in), plus speed/fault totals."""
    acc, health = {}, {}
    for f in glob.glob(os.path.join(RESULTS, variant, "*.jsonl")):
        for line in open(f):
            try:
                r = json.loads(line)
            except Exception:
                continue
            a, b = r["a"], r["b"]
            if a not in bots or b not in bots or bots[a][1] != r["ah"] or bots[b][1] != r["bh"]:
                continue  # a bot changed since: its old results no longer count
            for x, y, s, ss in ((a, b, r["s"], r["ss"]), (b, a, -r["s"], r["ss"])):
                t = acc.setdefault((x, y), [0, 0.0, 0.0])
                t[0] += r["n"]
                t[1] += s
                t[2] += ss
            for who, fk, mk, xk in ((a, "fa", "msa", "mxa"), (b, "fb", "msb", "mxb")):
                h = health.setdefault(who, {"faults": 0, "deals": 0, "ms": 0.0, "max_ms": 0.0})
                h["faults"] += r[fk]
                h["deals"] += r["n"]
                h["ms"] += r[mk] * r["n"]
                h["max_ms"] = max(h["max_ms"], r[xk])
    return acc, health


def pair_stats(acc, a, b):
    """bb/100 of a vs b and its standard error (None if never played)."""
    t = acc.get((a, b))
    if not t or t[0] == 0:
        return None
    n, s, ss = t
    mean = s / n
    var = max(0.0, (ss - n * mean * mean) / max(1, n - 1))
    return 25.0 * mean, 25.0 * (var / n) ** 0.5, n


def write_result(variant, line):
    d = os.path.join(RESULTS, variant)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"{machine()}-{os.getpid()}.jsonl")
    with open(path, "a") as f:
        f.write(json.dumps(line) + "\n")
    return path

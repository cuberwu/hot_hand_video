"""数值实验：输出 data/sim.json，动画里的数字都从这里读取。

1. 三次公平抛币的精确枚举（左杯、右杯、D）。
2. 零假设基准 b(n,p,k) 的精确递推（src/exact.py）：n=100/50、p=0.5，以及男队 1 号 p=0.54；
   以及 b(n, 0.5, 3) 随 n 变化的曲线。
3. 蒙特卡洛演示：40 万组 n=100、p=0.5 的独立投篮序列，D 的直方图与均值；n=50 的均值。
4. 非重叠分组的期望记录数与 MC 验证；跨球员直接汇总的构造示例（60% / 35%）。
"""
from __future__ import annotations

import itertools
import json
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from exact import exact_dist  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sim.json"
rng = np.random.default_rng(20261211)


def three_flips():
    rows = []
    for s in ("".join(t) for t in itertools.product("TH", repeat=3)):
        left = [s[i + 1] for i in range(2) if s[i] == "H"]
        right = [s[i + 1] for i in range(2) if s[i] == "T"]
        fl = Fraction(left.count("H"), len(left)) if left else None
        fr = Fraction(right.count("H"), len(right)) if right else None
        d = fl - fr if (fl is not None and fr is not None) else None
        rows.append({"seq": s, "left": left, "right": right,
                     "pl": None if fl is None else str(fl), "pr": None if fr is None else str(fr),
                     "d": None if d is None else str(d)})
    ds = [Fraction(r["d"]) for r in rows if r["d"] is not None]
    pl = [Fraction(r["pl"]) for r in rows if r["pl"] is not None]
    pr = [Fraction(r["pr"]) for r in rows if r["pr"] is not None]
    return {"rows": rows, "E_D": str(sum(ds) / len(ds)), "E_left": str(sum(pl) / len(pl)),
            "E_right": str(sum(pr) / len(pr)),
            "pooled_left": f"{sum(r['left'].count('H') for r in rows)}/{sum(len(r['left']) for r in rows)}"}


def streak_d(x: np.ndarray, k: int = 3):
    m, n = x.shape
    wh = np.ones((m, n - k), bool)
    wm = np.ones((m, n - k), bool)
    for j in range(k):
        wh &= x[:, j:n - k + j] == 1
        wm &= x[:, j:n - k + j] == 0
    nxt = x[:, k:]
    with np.errstate(invalid="ignore", divide="ignore"):
        ph = (wh & (nxt == 1)).sum(1) / wh.sum(1)
        pm = (wm & (nxt == 1)).sum(1) / wm.sum(1)
    return ph - pm


def mc(n, p=0.5, m=400_000):
    x = (rng.random((m, n)) < p).astype(np.int8)
    d = streak_d(x)
    d = d[~np.isnan(d)]
    hist, edges = np.histogram(d * 100, bins=np.arange(-100, 101, 5))
    return {"n": n, "p": p, "m": m, "valid": int(d.size), "mean_pp": float(d.mean() * 100),
            "hist": {"edges": edges.tolist(), "freq": (hist / hist.sum()).tolist()}}


def nonoverlap(n=100, p=0.5, m=400_000):
    x = (rng.random((m, n)) < p).astype(np.int8).reshape(m, n // 4, 4)
    hit3 = x[:, :, :3].sum(2) == 3
    miss3 = x[:, :, :3].sum(2) == 0
    fourth = x[:, :, 3]
    with np.errstate(invalid="ignore", divide="ignore"):
        d = (hit3 & (fourth == 1)).sum(1) / hit3.sum(1) - (miss3 & (fourth == 1)).sum(1) / miss3.sum(1)
    d = d[~np.isnan(d)]
    return {"windows_sliding": n - 3, "windows_blocks": n // 4,
            "E_records_sliding": (n - 3) * p ** 3, "E_records_blocks": n // 4 * p ** 3,
            "mc_mean_pp": float(d.mean() * 100)}


def pooled_players(p1=0.6, p2=0.35, n=100, m=100_000):
    """两名独立投篮的球员，直接把两人的窗口记录汇总后算 D。"""
    out = []
    for _ in range(1):
        xa = (rng.random((m, n)) < p1).astype(np.int8)
        xb = (rng.random((m, n)) < p2).astype(np.int8)
        cnt = {}
        for name, x in (("a", xa), ("b", xb)):
            wh = np.ones((m, n - 3), bool); wm = np.ones((m, n - 3), bool)
            for j in range(3):
                wh &= x[:, j:n - 3 + j] == 1
                wm &= x[:, j:n - 3 + j] == 0
            nx = x[:, 3:]
            cnt[name] = (wh.sum(1), (wh & (nx == 1)).sum(1), wm.sum(1), (wm & (nx == 1)).sum(1))
        H = cnt["a"][0] + cnt["b"][0]; Hh = cnt["a"][1] + cnt["b"][1]
        Mm = cnt["a"][2] + cnt["b"][2]; Mh = cnt["a"][3] + cnt["b"][3]
        ok = (H > 0) & (Mm > 0)
        d = Hh[ok] / H[ok] - Mh[ok] / Mm[ok]
        share_a_hit = float(cnt["a"][0].sum() / H.sum())
        share_a_miss = float(cnt["a"][2].sum() / Mm.sum())
        out = {"p1": p1, "p2": p2, "mean_pp": float(d.mean() * 100),
               "share_a_in_hit_cup": share_a_hit, "share_a_in_miss_cup": share_a_miss}
    return out


def exact_b(n, p, k=3):
    dist, valid = exact_dist(n, p, k)
    return sum(d * v for d, v in dist.items()) * 100, valid


if __name__ == "__main__":
    res = {"three_flips": three_flips()}
    b100, v100 = exact_b(100, 0.5)
    b50, _ = exact_b(50, 0.5)
    b54, _ = exact_b(100, 0.54)
    curve = []
    for n in (10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 100):
        curve.append([n, b50 if n == 50 else (b100 if n == 100 else exact_b(n, 0.5)[0])])
        print("curve", curve[-1], flush=True)
    res["exact"] = {"b100": b100, "b50": b50, "b100_p54": b54, "valid100": v100, "curve_p05_k3": curve}
    res["mc100"] = mc(100)
    res["mc50"] = {k: v for k, v in mc(50).items() if k != "hist"}
    res["nonoverlap"] = nonoverlap()
    res["pooled"] = pooled_players()
    # 论文 Table II / Section 3.3 / 3.5 的真实数据（不是模拟）
    res["paper"] = {
        "players": 26, "valid_players": 25, "raw_mean_pp": 3, "adj_mean_pp": 13, "positive": 19,
        "m1": {"n": 100, "hits": 54, "p_after_hits": 0.50, "n_after_hits": 12, "p_after_misses": 0.44,
               "n_after_misses": 9, "raw_pp": 6, "adj_pp": 14},
        "m8": {"n": 50, "raw_pp": 7, "bias_pp": -17, "adj_pp": 24},
        "bet_corr_prev": 0.40, "bet_corr_now": 0.02, "bet_reanalysis_pp": 7,
        "bias_adj": [.14, -.33, .02, -.03, -.33, .48, .47, .24, .56, .09, .14, .10, .19, .19,
                     -.25, .07, .23, .17, .08, -.18, .39, .15, .12, .48, -.04],
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    t = res["three_flips"]
    print("三次抛币 E[D] =", t["E_D"], " 左杯", t["E_left"], " 右杯", t["E_right"], " 汇总", t["pooled_left"])
    print(f"精确 b(100,.5)={b100:.3f}  b(50,.5)={b50:.3f}  b(100,.54)={b54:.3f}")
    print(f"MC n=100 {res['mc100']['mean_pp']:.3f}  n=50 {res['mc50']['mean_pp']:.3f}")
    print("非重叠", res["nonoverlap"])
    print("跨球员汇总", res["pooled"])

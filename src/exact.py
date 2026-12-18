"""零假设基准 b(n,p,k) 的精确计算（前向动态规划）。

状态 = (当前连串类型与长度(封顶 k), A, B, C, F)
A: 连中k后命中  B: 连中k后投失  C: 连失k后命中  F: 连失k后投失
相同状态的概率相加，不保存完整序列。完成 n 球后，舍弃 A+B=0 或 C+F=0 的状态，
按归一化概率对 D = A/(A+B) - C/(C+F) 求期望。
"""
from __future__ import annotations

from collections import defaultdict


def exact_dist(n: int, p: float, k: int = 3):
    """返回 (D 的取值 -> 概率) 的字典（已对“D 有定义”归一化）以及有定义的概率。"""
    # streak: (+L) 表示连中 L 球，(-L) 表示连失 L 球，0 表示空序列
    states = {(0, 0, 0, 0, 0): 1.0}
    for _ in range(n):
        nxt = defaultdict(float)
        for (s, A, B, C, F), pr in states.items():
            for hit, q in ((1, p), (0, 1 - p)):
                a, b, c, f = A, B, C, F
                if s >= k:
                    if hit: a += 1
                    else: b += 1
                elif s <= -k:
                    if hit: c += 1
                    else: f += 1
                if hit:
                    ns = min(s + 1, k) if s > 0 else 1
                else:
                    ns = max(s - 1, -k) if s < 0 else -1
                nxt[(ns, a, b, c, f)] += pr * q
        states = nxt
    dist = defaultdict(float)
    tot = 0.0
    for (_, A, B, C, F), pr in states.items():
        if A + B and C + F:
            d = A / (A + B) - C / (C + F)
            dist[round(d, 12)] += pr
            tot += pr
    return {d: v / tot for d, v in dist.items()}, tot


def baseline(n: int, p: float, k: int = 3) -> float:
    dist, _ = exact_dist(n, p, k)
    return sum(d * v for d, v in dist.items())


if __name__ == "__main__":
    for n, p in ((3, 0.5), (50, 0.5), (100, 0.5), (100, 0.54)):
        k = 1 if n == 3 else 3
        print(n, p, k, f"{baseline(n, p, k) * 100:.3f} pp")

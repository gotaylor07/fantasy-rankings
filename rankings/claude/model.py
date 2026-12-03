"""Small, dependency-free regression models, fit on the site's own database.

Ridge regression (linear least squares with a penalty that keeps weights modest) on
standardized inputs: transparent, fast to retrain every day, and hard to overfit.
"""
from __future__ import annotations

import math


def _solve(a, b):
    """Solve a x = b (a square, positive definite) by Gaussian elimination with pivoting."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        piv = m[c][c] or 1e-12
        for r in range(c + 1, n):
            f = m[r][c] / piv
            if f:
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))) / (m[r][r] or 1e-12)
    return x


class Ridge:
    def __init__(self, alpha: float = 5.0):
        self.alpha = alpha

    def fit(self, xs: list, ys: list, weights: list | None = None):
        n, d = len(xs), len(xs[0])
        wts = weights or [1.0] * n
        tw = sum(wts)
        self.mu = [sum(w * x[j] for w, x in zip(wts, xs)) / tw for j in range(d)]
        self.sd = [math.sqrt(sum(w * (x[j] - self.mu[j]) ** 2 for w, x in zip(wts, xs)) / tw) or 1.0 for j in range(d)]
        ybar = sum(w * y for w, y in zip(wts, ys)) / tw
        z = [[(x[j] - self.mu[j]) / self.sd[j] for j in range(d)] for x in xs]
        a = [[0.0] * d for _ in range(d)]
        b = [0.0] * d
        for w, zi, y in zip(wts, z, ys):
            yc = y - ybar
            for j in range(d):
                wz = w * zi[j]
                b[j] += wz * yc
                row = a[j]
                for k in range(j, d):
                    row[k] += wz * zi[k]
        for j in range(d):
            for k in range(j):
                a[j][k] = a[k][j]
            a[j][j] += self.alpha * tw / n
        self.coef = _solve(a, b)
        self.intercept = ybar
        return self

    def predict(self, x: list) -> float:
        return self.intercept + sum(c * (v - m) / s for c, v, m, s in zip(self.coef, x, self.mu, self.sd))

    def weights(self, names: list) -> dict:
        """Each input's weight per standard deviation, for showing what the model leans on."""
        return {n: round(c, 3) for n, c in zip(names, self.coef)}


def spearman(a: list, b: list) -> float | None:
    """Rank correlation (1 = same order, 0 = unrelated)."""
    n = len(a)
    if n < 3:
        return None
    def ranks(v):
        order = sorted(range(n), key=lambda i: v[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j + 1 < n and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = math.sqrt(sum((x - ma) ** 2 for x in ra))
    vb = math.sqrt(sum((y - mb) ** 2 for y in rb))
    return cov / (va * vb) if va and vb else None

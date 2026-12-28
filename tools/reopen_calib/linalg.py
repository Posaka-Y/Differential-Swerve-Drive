"""Pure-Python numerical linear algebra and robust optimization primitives.

Zero third-party dependencies so the pipeline runs identically on dev PCs,
mini PCs, and CI environments with standard Python 3.12+.
"""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple


def is_finite(x: float) -> bool:
    return math.isfinite(x)


def mean(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def std(values: Sequence[float], ddof: int = 0) -> float:
    n = len(values)
    if n <= ddof:
        return 0.0
    m = mean(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / (n - ddof))


def rmse(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    return math.sqrt(sum(v * v for v in values) / len(values))


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile for q in [0, 100]."""
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    pos = max(0.0, min(100.0, q)) / 100.0 * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(len(s) - 1, lo + 1)
    frac = pos - lo
    return float(s[lo] * (1.0 - frac) + s[hi] * frac)


def median(values: Sequence[float]) -> float:
    return percentile(values, 50.0)


def mad(values: Sequence[float]) -> float:
    """Scaled Median Absolute Deviation (consistent with Gaussian std)."""
    if not values:
        return 0.0
    med = median(values)
    devs = [abs(v - med) for v in values]
    return 1.4826 * median(devs)


def solve_linear(a_in: Sequence[Sequence[float]], b_in: Sequence[float]) -> List[float]:
    """Solve A x = b via Gaussian elimination with partial pivoting."""
    n = len(b_in)
    if n == 0:
        return []
    a = [list(map(float, row)) + [float(b_in[i])] for i, row in enumerate(a_in)]
    for col in range(n):
        pivot_row = max(range(col, n), key=lambda r: abs(a[r][col]))
        pivot_val = a[pivot_row][col]
        if abs(pivot_val) < 1e-14:
            raise ValueError(f"Singular or ill-conditioned matrix at column {col}")
        if pivot_row != col:
            a[col], a[pivot_row] = a[pivot_row], a[col]
        inv_p = 1.0 / a[col][col]
        row_c = a[col]
        for j in range(col, n + 1):
            row_c[j] *= inv_p
        for r in range(n):
            if r == col:
                continue
            factor = a[r][col]
            if factor == 0.0:
                continue
            row_r = a[r]
            for j in range(col, n + 1):
                row_r[j] -= factor * row_c[j]
    return [a[i][n] for i in range(n)]


def matvec(A: Sequence[Sequence[float]], x: Sequence[float]) -> List[float]:
    return [sum(aij * xj for aij, xj in zip(row, x)) for row in A]


def weighted_lstsq(
    A: Sequence[Sequence[float]],
    b: Sequence[float],
    weights: Optional[Sequence[float]] = None,
    ridge: float = 1e-10,
) -> List[float]:
    """Solve min_x sum_i w_i (A_i x - b_i)^2 + ridge * ||x||^2."""
    m = len(A)
    if m == 0:
        raise ValueError("Empty design matrix")
    n = len(A[0])
    ata = [[0.0] * n for _ in range(n)]
    atb = [0.0] * n
    for i in range(m):
        wi = 1.0 if weights is None else float(weights[i])
        if wi <= 0.0:
            continue
        row = A[i]
        bi = float(b[i])
        for j in range(n):
            wj = wi * row[j]
            atb[j] += wj * bi
            for k in range(j, n):
                ata[j][k] += wj * row[k]
    for j in range(n):
        ata[j][j] += ridge
        for k in range(j):
            ata[j][k] = ata[k][j]
    return solve_linear(ata, atb)


def irls_huber(
    A: Sequence[Sequence[float]],
    b: Sequence[float],
    delta: Optional[float] = None,
    huber_k: float = 1.345,
    max_iter: int = 35,
    tol: float = 1e-8,
    ridge: float = 1e-10,
) -> Tuple[List[float], List[float], List[float]]:
    """Iteratively Reweighted Least Squares with Huber loss.

    Returns (params, residuals, weights).
    """
    m = len(A)
    if m == 0:
        raise ValueError("Empty design matrix for IRLS")
    x = weighted_lstsq(A, b, weights=None, ridge=ridge)
    weights = [1.0] * m
    residuals = [float(b[i]) - sum(A[i][j] * x[j] for j in range(len(x))) for i in range(m)]

    for _ in range(max_iter):
        scale = mad(residuals)
        if scale < 1e-12:
            scale = std(residuals)
        if scale < 1e-12:
            break
        thr = delta if delta is not None else huber_k * scale
        thr = max(thr, 1e-12)
        weights = [1.0 if abs(r) <= thr else thr / abs(r) for r in residuals]
        x_new = weighted_lstsq(A, b, weights=weights, ridge=ridge)
        step = math.sqrt(sum((a - c) ** 2 for a, c in zip(x_new, x)))
        x = x_new
        residuals = [float(b[i]) - sum(A[i][j] * x[j] for j in range(len(x))) for i in range(m)]
        if step < tol:
            break
    return x, residuals, weights


def sigmoid(z: float) -> float:
    if z >= 0.0:
        ez = math.exp(-min(z, 60.0))
        return 1.0 / (1.0 + ez)
    ez = math.exp(max(z, -60.0))
    return ez / (1.0 + ez)


def fit_logistic_newton(
    X: Sequence[Sequence[float]],
    y: Sequence[float],
    sample_weights: Optional[Sequence[float]] = None,
    l2: float = 1e-3,
    unpenalized_cols: Tuple[int, ...] = (0,),
    max_iter: int = 60,
    tol: float = 1e-8,
) -> List[float]:
    """L2-regularized binary logistic regression via damped Newton-Raphson (IRLS)."""
    m = len(X)
    if m == 0:
        raise ValueError("Empty feature matrix")
    n = len(X[0])
    beta = [0.0] * n
    sw = [1.0] * m if sample_weights is None else [float(w) for w in sample_weights]
    unpen = set(unpenalized_cols)

    def neg_log_lik(b_vec: Sequence[float]) -> float:
        total = 0.0
        for i in range(m):
            z = sum(X[i][j] * b_vec[j] for j in range(n))
            # log(1 + exp(z)) - y*z safely
            if z > 0.0:
                ll = z + math.log1p(math.exp(-min(z, 60.0))) - y[i] * z
            else:
                ll = math.log1p(math.exp(max(z, -60.0))) - y[i] * z
            total += sw[i] * ll
        for j in range(n):
            if j not in unpen:
                total += 0.5 * l2 * b_vec[j] * b_vec[j]
        return total

    cur_loss = neg_log_lik(beta)
    for _ in range(max_iter):
        grad = [0.0] * n
        hess = [[0.0] * n for _ in range(n)]
        for i in range(m):
            z = sum(X[i][j] * beta[j] for j in range(n))
            p = sigmoid(z)
            wi = sw[i] * max(p * (1.0 - p), 1e-9)
            diff = sw[i] * (p - y[i])
            row = X[i]
            for j in range(n):
                grad[j] += diff * row[j]
                wj = wi * row[j]
                for k in range(j, n):
                    hess[j][k] += wj * row[k]
        for j in range(n):
            reg = 1e-8 if j in unpen else l2
            grad[j] += (0.0 if j in unpen else l2 * beta[j])
            hess[j][j] += reg
            for k in range(j):
                hess[j][k] = hess[k][j]

        try:
            step = solve_linear(hess, [-g for g in grad])
        except ValueError:
            break

        # Backtracking line search
        alpha = 1.0
        accepted = False
        while alpha >= 1e-4:
            cand = [beta[j] + alpha * step[j] for j in range(n)]
            cand_loss = neg_log_lik(cand)
            if cand_loss <= cur_loss + 1e-12:
                beta = cand
                cur_loss = cand_loss
                accepted = True
                break
            alpha *= 0.5
        if not accepted:
            break
        if math.sqrt(sum((alpha * s) ** 2 for s in step)) < tol:
            break
    return beta


def eig_sym_2x2(a: float, b: float, c: float) -> Tuple[Tuple[float, float], Tuple[Tuple[float, float], Tuple[float, float]]]:
    """Eigenvalues (lam1 <= lam2) and unit eigenvectors of [[a, b], [b, c]]."""
    tr = a + c
    diff = a - c
    disc = math.hypot(diff, 2.0 * b)
    lam1 = 0.5 * (tr - disc)
    lam2 = 0.5 * (tr + disc)
    if abs(b) < 1e-15:
        if a <= c:
            return (lam1, lam2), ((1.0, 0.0), (0.0, 1.0))
        return (lam1, lam2), ((0.0, 1.0), (1.0, 0.0))
    # For lam1: (a - lam1) vx + b vy = 0 -> (-b, a - lam1)
    v1x, v1y = -b, a - lam1
    n1 = math.hypot(v1x, v1y)
    if n1 < 1e-15:
        v1x, v1y = 1.0, 0.0
    else:
        v1x, v1y = v1x / n1, v1y / n1
    v2x, v2y = -v1y, v1x
    return (lam1, lam2), ((v1x, v1y), (v2x, v2y))

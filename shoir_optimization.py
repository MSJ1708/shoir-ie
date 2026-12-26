"""Reusable optimization engines for Shoir-IE.

Includes LP, quadratic/nonlinear, robust LP, stochastic LP and Pareto helpers.
The existing production MILP network solver remains untouched and can continue
to use PuLP; these engines fill the adjacent optimization method gaps.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, linprog, minimize


def solve_linear_program(
    c: Sequence[float],
    *,
    A_ub: Sequence[Sequence[float]] | None = None,
    b_ub: Sequence[float] | None = None,
    A_eq: Sequence[Sequence[float]] | None = None,
    b_eq: Sequence[float] | None = None,
    bounds: Sequence[tuple[float | None, float | None]] | None = None,
) -> dict[str, Any]:
    c_arr = np.asarray(c, dtype=float)
    if c_arr.ndim != 1 or c_arr.size == 0:
        raise ValueError("Objective coefficients must be a non-empty vector.")
    result = linprog(
        c_arr,
        A_ub=np.asarray(A_ub, dtype=float) if A_ub is not None else None,
        b_ub=np.asarray(b_ub, dtype=float) if b_ub is not None else None,
        A_eq=np.asarray(A_eq, dtype=float) if A_eq is not None else None,
        b_eq=np.asarray(b_eq, dtype=float) if b_eq is not None else None,
        bounds=list(bounds) if bounds is not None else [(0, None)] * len(c_arr),
        method="highs",
    )
    return {
        "status": "Optimal" if bool(result.success) else str(result.message),
        "success": bool(result.success),
        "objective": float(result.fun) if result.success else float("nan"),
        "variables": np.asarray(result.x, dtype=float) if result.success else np.full(len(c_arr), np.nan),
        "message": str(result.message),
        "iterations": int(getattr(result, "nit", 0) or 0),
    }


FEASIBILITY_TOLERANCE = 1e-6
OPTIMALITY_TOLERANCE = 1e-6


def solve_quadratic_program(
    linear: Sequence[float],
    quadratic: Sequence[Sequence[float]],
    *,
    A_ub: Sequence[Sequence[float]] | None = None,
    b_ub: Sequence[float] | None = None,
    A_eq: Sequence[Sequence[float]] | None = None,
    b_eq: Sequence[float] | None = None,
    bounds: Sequence[tuple[float | None, float | None]] | None = None,
    x0: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Minimise c'x + 0.5 x'Qx over linear constraints and bounds.

    "Optimal" is reported only for a convex objective (Q positive semidefinite)
    whose optimality gap has been closed: a linear program gives a lower bound
    on every feasible point, and the answer must reach it. A non-convex problem
    returns the best of several local searches and says so.
    """
    c = np.asarray(linear, dtype=float)
    Q = np.asarray(quadratic, dtype=float)
    n = c.size
    if c.ndim != 1 or n == 0:
        raise ValueError("Objective coefficients must be a non-empty vector.")
    if Q.shape != (n, n):
        raise ValueError("Quadratic matrix shape must match the objective vector.")
    if not (np.isfinite(c).all() and np.isfinite(Q).all()):
        raise ValueError("Every objective coefficient must be a finite number.")
    Q = (Q + Q.T) / 2.0  # x'Qx depends only on the symmetric part of Q.
    limits = [(None if lo is None or lo == -np.inf else float(lo), None if hi is None or hi == np.inf else float(hi))
              for lo, hi in (bounds if bounds is not None else [(0.0, None)] * n)]
    region: dict[str, Any] = {"bounds": limits}
    constraints = []
    if A_ub is not None and b_ub is not None and len(b_ub):
        region.update(A_ub=np.asarray(A_ub, float), b_ub=np.asarray(b_ub, float))
        constraints.append(LinearConstraint(region["A_ub"], -np.inf, region["b_ub"]))
    if A_eq is not None and b_eq is not None and len(b_eq):
        region.update(A_eq=np.asarray(A_eq, float), b_eq=np.asarray(b_eq, float))
        constraints.append(LinearConstraint(region["A_eq"], region["b_eq"], region["b_eq"]))
    lower = np.asarray([-np.inf if lo is None else lo for lo, _ in limits], float)
    upper = np.asarray([np.inf if hi is None else hi for _, hi in limits], float)

    def linear_minimum(cost: np.ndarray):
        return linprog(cost, method="highs", **region)

    def outcome(status: str, *, success: bool, x: np.ndarray | None = None, message: str = "", iterations: int = 0, gap: float = float("nan"), convex: bool) -> dict[str, Any]:
        return {
            "status": status, "success": success, "proven_optimal": status == "Optimal", "convex": convex,
            "objective": float(c @ x + 0.5 * x @ Q @ x) if x is not None else float("nan"),
            "variables": x if x is not None else np.full(n, np.nan),
            "optimality_gap": gap, "message": message or status, "iterations": iterations,
        }

    eigenvalues = np.linalg.eigvalsh(Q)
    convex = bool(eigenvalues.min() >= -1e-9 * np.abs(eigenvalues).max())
    first = linear_minimum(np.zeros(n))
    if first.x is None:
        return outcome("Infeasible", success=False, convex=convex, message="No values satisfy every constraint and bound.")

    starts = [np.asarray(first.x, float)]
    if x0 is not None and len(x0) == n:
        starts.insert(0, np.clip(np.asarray(x0, float), lower, upper))
    if convex:
        # The objective falls without limit along a direction the constraints allow if and only if
        # the quadratic part is flat there (Qd = 0) and the linear part decreases.
        flat = [Q] + ([region["A_eq"]] if "A_eq" in region else [])
        ray = linprog(
            c, A_ub=region.get("A_ub"), b_ub=np.zeros(len(region["b_ub"])) if "b_ub" in region else None,
            A_eq=np.vstack(flat), b_eq=np.zeros(sum(len(block) for block in flat)),
            bounds=[(0.0 if np.isfinite(lo) else -1.0, 0.0 if np.isfinite(hi) else 1.0) for lo, hi in zip(lower, upper)],
            method="highs",
        )
        if ray.success and ray.fun < -1e-9 * max(1.0, np.abs(c).max()):
            return outcome("Unbounded", success=False, convex=True, message="The objective can be improved without limit. Add an upper bound or a constraint.")
    else:
        rng = np.random.default_rng(0)
        for direction in [*np.eye(n), *-np.eye(n), c, *rng.normal(size=(20, n))]:
            corner = linear_minimum(direction)
            if corner.x is None:
                raise ValueError(
                    "The objective is not convex and at least one variable has no limit, so a best answer may not exist. "
                    "Enter an upper bound for every variable."
                )
            starts.append(np.asarray(corner.x, float))

    best: np.ndarray | None = None
    iterations = 0
    scale = max(float(np.abs(c).max()), float(np.abs(Q).max())) or 1.0

    def value(x: np.ndarray) -> float:
        return float(c @ x + 0.5 * x @ Q @ x)

    def search(start: np.ndarray) -> None:
        nonlocal best, iterations
        result = minimize(lambda x: value(x) / scale, start, jac=lambda x: (c + Q @ x) / scale, method="SLSQP",
                          bounds=Bounds(lower, upper), constraints=constraints, options={"maxiter": 2000, "ftol": 1e-14})
        iterations += int(getattr(result, "nit", 0) or 0)
        for x in (np.clip(np.asarray(result.x, float), lower, upper), start):
            if np.isfinite(x).all() and _constraint_violation(x, region, lower, upper) <= FEASIBILITY_TOLERANCE and (best is None or value(x) < value(best)):
                best = x

    for start in starts:
        search(start)
    if best is None:
        return outcome("Not solved", success=False, convex=convex, iterations=iterations, message="The search did not reach a point that satisfies the constraints.")
    if not convex:
        return outcome("Local solution, not proven best", success=True, x=best, convex=False, iterations=iterations,
                       message="The objective is not convex. This is the best of several searches; a better answer may exist.")
    # A convex objective lies above its tangent, so the tangent's minimum over the feasible points
    # around the answer limits how much better any of them can be. The box is ten times the answer's size.
    gap = float("inf")
    for _ in range(25):
        slope = c + Q @ best
        reach = 10.0 * (1.0 + float(np.abs(best).max()))
        region["bounds"] = list(zip(np.maximum(lower, best - reach), np.minimum(upper, best + reach)))
        bound = linear_minimum(slope)
        if not bound.success:
            break
        gap = max(0.0, float(slope @ (best - bound.x)))
        if gap <= OPTIMALITY_TOLERANCE * max(1.0, abs(value(best))):
            return outcome("Optimal", success=True, x=best, convex=True, iterations=iterations, gap=gap)
        # Not closed: take the best step towards the point that gave the bound, then search again.
        step = bound.x - best
        curvature = float(step @ Q @ step)
        search(best + step * min(1.0, gap / curvature if curvature > 0 else 1.0))
    return outcome("Best found, not proven optimal", success=True, x=best, convex=True, iterations=iterations, gap=gap)


def _constraint_violation(x: np.ndarray, region: Mapping[str, Any], lower: np.ndarray, upper: np.ndarray) -> float:
    """Largest amount by which x breaks a constraint or bound, relative to the size of its limit."""
    worst = max(float(np.max(lower - x, initial=0.0)), float(np.max(x - upper, initial=0.0)))
    if "A_ub" in region:
        worst = max(worst, float(np.max((region["A_ub"] @ x - region["b_ub"]) / np.maximum(1.0, np.abs(region["b_ub"])), initial=0.0)))
    if "A_eq" in region:
        worst = max(worst, float(np.max(np.abs(region["A_eq"] @ x - region["b_eq"]) / np.maximum(1.0, np.abs(region["b_eq"])), initial=0.0)))
    return worst


def solve_robust_linear_program(
    scenario_objectives: Sequence[Sequence[float]],
    *,
    A_ub: Sequence[Sequence[float]] | None = None,
    b_ub: Sequence[float] | None = None,
    A_eq: Sequence[Sequence[float]] | None = None,
    b_eq: Sequence[float] | None = None,
    bounds: Sequence[tuple[float | None, float | None]] | None = None,
) -> dict[str, Any]:
    scenarios = np.asarray(scenario_objectives, dtype=float)
    if scenarios.ndim != 2 or scenarios.shape[0] < 2:
        raise ValueError("Robust optimization requires at least two scenario objective vectors.")
    n = scenarios.shape[1]
    # Add t as the last variable and enforce c_s*x <= t for every scenario.
    robust_A = []
    robust_b = []
    for c in scenarios:
        row = np.r_[c, -1.0]
        robust_A.append(row)
        robust_b.append(0.0)
    if A_ub is not None and b_ub is not None:
        for row,b in zip(np.asarray(A_ub,float),np.asarray(b_ub,float)):
            robust_A.append(np.r_[row,0.0]); robust_b.append(float(b))
    robust_bounds = list(bounds) if bounds is not None else [(0.0,None)]*n
    robust_bounds.append((None,None))
    c_t = np.r_[np.zeros(n), 1.0]
    result = linprog(c_t,A_ub=np.asarray(robust_A,float),b_ub=np.asarray(robust_b,float),A_eq=np.c_[np.asarray(A_eq,float),np.zeros(len(A_eq))] if A_eq is not None else None,b_eq=b_eq,bounds=robust_bounds,method="highs")
    return {
        "status":"Optimal" if bool(result.success) else str(result.message),
        "success":bool(result.success),
        "worst_case_objective":float(result.x[-1]) if result.success else float("nan"),
        "objective":float(result.fun) if result.success else float("nan"),
        "variables":np.asarray(result.x[:-1],float) if result.success else np.full(n,np.nan),
        "scenario_objectives":scenarios,
        "message":str(result.message),
    }


def solve_stochastic_linear_program(
    scenario_objectives: Sequence[Sequence[float]],
    probabilities: Sequence[float] | None = None,
    risk_aversion: float = 0.0,
    *,
    A_ub: Sequence[Sequence[float]] | None = None,
    b_ub: Sequence[float] | None = None,
    A_eq: Sequence[Sequence[float]] | None = None,
    b_eq: Sequence[float] | None = None,
    bounds: Sequence[tuple[float | None, float | None]] | None = None,
) -> dict[str, Any]:
    """Sample-average stochastic objective with a risk penalty proxy."""
    scenarios=np.asarray(scenario_objectives,dtype=float)
    if scenarios.ndim != 2 or scenarios.shape[0] < 2: raise ValueError("Need at least two stochastic scenarios.")
    probs=np.asarray(probabilities if probabilities is not None else np.full(scenarios.shape[0],1.0/scenarios.shape[0]),dtype=float)
    if probs.shape!=(len(scenarios),) or not np.isfinite(probs).all() or (probs<0).any() or probs.sum()<=0:
        raise ValueError("Enter one probability of zero or more for each scenario. At least one must be above zero.")
    if not (np.isfinite(risk_aversion) and risk_aversion>=0): raise ValueError("Risk aversion must be a number of zero or more.")
    probs=probs/probs.sum()
    expected=np.sum(scenarios*probs[:,None],axis=0)
    sd=np.sqrt(np.sum(((scenarios-expected)**2)*probs[:,None],axis=0))
    effective=expected+float(risk_aversion)*sd
    result=solve_linear_program(effective,A_ub=A_ub,b_ub=b_ub,A_eq=A_eq,b_eq=b_eq,bounds=bounds)
    result.update({"expected_coefficients":expected,"scenario_std":sd,"risk_aversion":float(risk_aversion),"probabilities":probs})
    return result


def pareto_mask(values: Any, minimize: Sequence[bool]) -> tuple[np.ndarray, np.ndarray]:
    """Return (non-dominated, complete) row masks for a table of objective values.

    A row with a missing or non-numeric objective cannot be compared, so it is
    not on the frontier and it cannot remove another row from it.
    """
    frame = pd.DataFrame(values).apply(pd.to_numeric, errors="coerce")
    if frame.shape[1] != len(minimize):
        raise ValueError("Say for each objective whether it is minimised or maximised.")
    costs = frame.to_numpy(dtype=float) * np.where(np.asarray(minimize, bool), 1.0, -1.0)
    complete = np.isfinite(costs).all(axis=1)
    usable = costs[complete]
    keep = complete.copy()
    for i in np.flatnonzero(complete):
        keep[i] = not ((usable <= costs[i]).all(axis=1) & (usable < costs[i]).any(axis=1)).any()
    return keep, complete


def pareto_weight_sweep(
    objectives: pd.DataFrame,
    objective_columns: Sequence[str],
    *,
    weights: Sequence[float] | None = None,
    minimize: Sequence[bool] | None = None,
) -> pd.DataFrame:
    cols=[str(c) for c in objective_columns]
    if not cols or not set(cols).issubset(objectives.columns): raise ValueError("Objective columns not found.")
    d=objectives.copy()
    mins=list(minimize if minimize is not None else [True]*len(cols))
    if len(mins)!=len(cols): raise ValueError("minimize must match objective count.")
    keep,complete=pareto_mask(d[cols],mins)
    normalized={}
    for c,mn in zip(cols,mins):
        x=pd.to_numeric(d[c],errors="coerce").where(complete)
        lo,hi=x.min(),x.max()
        norm=(x-lo)/(hi-lo) if hi>lo else x*0.0
        normalized[c]=norm if mn else 1-norm
    if weights is None: weights=[1.0/len(cols)]*len(cols)
    w=np.asarray(weights,float)
    if w.shape!=(len(cols),) or not np.isfinite(w).all() or (w<0).any() or w.sum()<=0: raise ValueError("weights must match objectives, be zero or more, and sum positive.")
    w=w/w.sum()
    d["Composite Score"]=sum(float(wi)*normalized[c] for wi,c in zip(w,cols))
    # A row with a missing objective has no score and is never a candidate.
    d["Pareto Candidate"]=keep
    return d.sort_values(["Pareto Candidate","Composite Score"],ascending=[False,True]).reset_index(drop=True)

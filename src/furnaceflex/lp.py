"""Linear program of the micro-grid with an electric furnace as flexible thermal load.

Variables per hour: imp, exp, cur (PV curtailment), P (furnace electric power), E (stored heat above the lower
temperature limit, MWh), q (useful heat to the product, MW), Z (cumulative product heat), ch, dis, soc (battery);
plus the peak import and slacks. Furnace balance per hour (explicit in the state at the start of the hour):
  E_t = E_{t-1} (1 - ua/C) + eta P_t - q_t - ua (T_min - T_amb)
Product schedule: the plant needs q_prod while producing (weekdays 06-22). With shift hours k > 0 the heat may be
delivered up to k hours earlier or later (cumulative delivered heat stays between the schedule k hours back and k
hours ahead), limited by q_max. Temperature stays in the window [T_min, T_max] at all times (the quality limit).
Ramp limits of the furnace and the time inside an hour are not modelled.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import sparse
from scipy.optimize import linprog

from .config import Furnace, Microgrid

NV = 10  # variables per hour
METHOD = "highs"


@dataclass
class State:
    E: float
    Z: float
    soc: float
    peak: float


def schedule(workday: np.ndarray, hour: np.ndarray, f: Furnace) -> np.ndarray:
    on = (workday == 1) & (hour >= f.shift_start) & (hour < f.shift_end)
    return np.where(on, f.q_prod, 0.0)


def cum_bounds(S: np.ndarray, k: int, base_cum: float):
    """Bounds on the cumulative delivered heat at the end of each hour: between the schedule k hours back and k hours
    ahead; the schedule of the horizon is delivered by its end."""
    c = base_cum + np.cumsum(S)
    H = len(S)
    lo = np.array([c[t - k] if t - k >= 0 else base_cum for t in range(H)])
    hi = np.array([c[min(t + k, H - 1)] for t in range(H)])
    lo[-1] = hi[-1] = c[-1]
    return lo, hi


def solve(base, pv, price, S, st: State, f: Furnace, g: Microgrid, shift_k: int = 0, thermal_flex: bool = True,
          peak_floor: float = 0.0, base_cum: float = 0.0, e_ref: float | None = None, adder: float | None = None):
    """Plan over H hours. base, pv: MW; price: EUR/MWh; S: scheduled product heat MW. Returns decisions and the cost."""
    H = len(base)
    adder = g.adder if adder is None else adder
    n = NV * H + 4
    idx = {name: np.arange(H) + k * H for k, name in enumerate(["imp", "exp", "cur", "P", "E", "q", "Z", "ch", "dis", "soc"])}
    PK, SE, SB, SQ = NV * H, NV * H + 1, NV * H + 2, NV * H + 3
    p = np.asarray(price) / 1000.0     # EUR per kWh -> costs per MWh below: multiply by 1000
    c = np.zeros(n)
    c[idx["imp"]] = (p + adder) * 1000.0
    c[idx["exp"]] = -p * 1000.0
    c[idx["dis"]] = g.wear * 1000.0
    c[idx["cur"]] = 0.1
    c[PK] = g.demand_charge * 1000.0                   # EUR per MW of the annual peak import
    c[SE] = c[SB] = c[SQ] = 5000.0
    # equality constraints
    I = sparse.identity(H, format="csr")
    L = sparse.diags([np.ones(H - 1)], [-1], shape=(H, H), format="csr")   # shift by one hour
    blocks = []
    rhs = []

    names = list(idx)

    def row(**coef):
        parts = [coef.get(nm, sparse.csr_matrix((H, H))) for nm in names]
        parts.append(sparse.csr_matrix((H, 4)))
        return sparse.hstack(parts, format="csr")

    # balance: imp - exp - cur - P - ch + dis = base - pv
    blocks.append(row(imp=I, exp=-I, cur=-I, P=-I, ch=-I, dis=I)); rhs.append(base - pv)
    # furnace: E_t - (1-slope) E_{t-1} - eta P_t + q_t = -loss_const
    a = 1.0 - f.loss_slope
    r = -f.loss_const * np.ones(H)
    r[0] += a * st.E
    blocks.append(row(E=I - a * L, P=-f.eta * I, q=I)); rhs.append(r)
    # cumulative product heat
    r = np.zeros(H); r[0] = st.Z
    blocks.append(row(Z=I - L, q=-I)); rhs.append(r)
    # battery
    r = np.zeros(H); r[0] = st.soc
    blocks.append(row(soc=I - L, ch=-g.eta_b * I, dis=I / g.eta_b)); rhs.append(r)
    A_eq = sparse.vstack(blocks).tocsr()
    b_eq = np.concatenate(rhs)
    # inequalities: imp_t - peak <= 0; end targets
    A1 = row(imp=I).tolil()
    A1[:, PK] = -1
    A1 = A1.tocsr()
    A2 = sparse.lil_matrix((2, n))
    A2[0, idx["E"][-1]] = -1; A2[0, SE] = -1               # E_end + shortfall >= target
    A2[1, idx["soc"][-1]] = -1; A2[1, SB] = -1
    e_ref = 0.5 * f.e_max if e_ref is None else e_ref
    A_ub = sparse.vstack([A1, A2.tocsr()]).tocsr()
    b_ub = np.concatenate([np.zeros(H), [-e_ref, -min(g.batt_mwh * 0.5, g.batt_mwh)]])
    lo = np.zeros(n)
    hi = np.full(n, np.inf)
    hi[idx["imp"]] = g.import_limit
    hi[idx["exp"]] = g.export_limit
    hi[idx["cur"]] = np.maximum(pv, 0)
    hi[idx["P"]] = f.p_max
    if thermal_flex:
        hi[idx["E"]] = f.e_max
    else:
        lo[idx["E"]] = hi[idx["E"]] = e_ref
    if shift_k == 0:
        lo[idx["q"]] = hi[idx["q"]] = S
        zc = base_cum + np.cumsum(S)
        lo[idx["Z"]] = hi[idx["Z"]] = zc
    else:
        hi[idx["q"]] = f.q_max
        zlo, zhi = cum_bounds(S, shift_k, base_cum)
        lo[idx["Z"]], hi[idx["Z"]] = zlo, zhi
    hi[idx["ch"]] = hi[idx["dis"]] = g.batt_mw
    lo[idx["soc"]], hi[idx["soc"]] = g.soc_min * g.batt_mwh, g.batt_mwh
    lo[PK] = max(st.peak, peak_floor)
    hi[PK] = g.import_limit
    c = c / 1000.0                    # objective in kEUR: keeps the cost range moderate for the solver
    res = None
    for meth in (METHOD, "highs-ds", "highs-ipm"):   # HiGHS occasionally returns an unknown status on degenerate hours
        try:
            res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=np.column_stack([lo, hi]), method=meth)
        except Exception:
            res = None
            continue
        if res.status == 0:
            break
    if res is None or res.status != 0:
        raise RuntimeError("LP failed: " + (res.message if res is not None else "solver error"))
    x = res.x
    out = {k: x[v] for k, v in idx.items()}
    out["peak"] = x[PK]
    out["objective"] = res.fun * 1000.0
    out["slack"] = x[[SE, SB, SQ]]
    return out

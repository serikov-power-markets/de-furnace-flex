"""Year simulations: perfect-foresight annual optimum and day-ahead MPC with forecasts."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import lp
from .config import Furnace, Microgrid

SITE_ROOT = Path(__import__("siteems").__file__).resolve().parents[2]   # the de-site-energy-management repository


def load_inputs(g: Microgrid, f: Furnace) -> dict:
    """Hourly test year (1 June 2016 to 31 May 2017) from the site study, scaled to the micro-grid (MW)."""
    from siteems import run as siterun
    d = siterun.prepare()
    t = d.loc[siterun.TEST_START:siterun.TEST_END].copy()
    cache = SITE_ROOT / "results" / "forecasts.csv.gz"
    a = pd.read_csv(cache, header=[0, 1], index_col=0)
    a.index = pd.to_datetime(a.index, utc=True)
    fc = a["ml_weather"].loc[t.index]
    fc = fc.fillna(t[["load", "cooling", "pv"]].shift(168).reindex(columns=fc.columns)).ffill()
    sc_load = g.load_scale / 1000.0
    sc_pv = g.pv_kwp / siterun.PV_KWP / 1000.0
    out = {
        "index": t.index, "hour": t["hour"].to_numpy(), "workday": t["workday"].to_numpy(), "month": t["month"].to_numpy(),
        "price": t["price"].to_numpy(),
        "base": t["load"].to_numpy() * sc_load, "pv": t["pv"].to_numpy() * sc_pv,
        "base_fc": fc["load"].to_numpy() * sc_load, "pv_fc": fc["pv"].to_numpy() * sc_pv,
    }
    out["S"] = lp.schedule(out["workday"], out["hour"], f)
    # peak floor from the training months only: 99.9th percentile of the import of the inflexible plant
    tr = d.loc[:siterun.TEST_START].iloc[:-1]
    s_tr = lp.schedule(tr["workday"].to_numpy(), tr["hour"].to_numpy(), f)
    p_follow = (s_tr + f.loss_const + f.loss_slope * 0.5 * f.e_max) / f.eta
    net_tr = tr["load"].to_numpy() * sc_load - tr["pv"].to_numpy() * sc_pv + p_follow
    out["train_peak_floor"] = float(np.quantile(np.maximum(net_tr, 0), 0.999))
    return out


def bill(x: dict, imp, exp, dis, peak, g: Microgrid) -> dict:
    p = x["price"]
    energy = float((imp * (p + g.adder * 1000.0)).sum())
    export = float((exp * p).sum())
    demand = g.demand_charge * 1000.0 * peak
    wear = float(dis.sum() * g.wear * 1000.0)
    return {"energy_eur": energy - export, "demand_eur": demand, "wear_eur": wear,
            "total_eur": energy - export + demand + wear, "peak_mw": float(peak)}


def perfect(x: dict, f: Furnace, g: Microgrid, shift_k=0, thermal_flex=True) -> dict:
    n = len(x["price"])
    e_ref = 0.5 * f.e_max
    st = lp.State(E=e_ref, Z=0.0, soc=0.5 * g.batt_mwh, peak=0.0)
    o = lp.solve(x["base"], x["pv"], x["price"], x["S"], st, f, g, shift_k, thermal_flex, e_ref=e_ref)
    b = bill(x, o["imp"], o["exp"], o["dis"], o["imp"].max(), g)
    b["slack"] = float(o["slack"].sum())
    return {**b, "flows": o}


def horizon_end(i: int, hours: np.ndarray, n: int) -> int:
    h = hours[i]
    return min(i + (24 - h) + (24 if h >= 13 else 0), n)


def mpc(x: dict, f: Furnace, g: Microgrid, shift_k=0, thermal_flex=True, phi=0.8, peak_floor=0.0) -> dict:
    n = len(x["price"])
    e_ref = 0.5 * f.e_max
    E, Z, soc, peak = e_ref, 0.0, 0.5 * g.batt_mwh, 0.0
    cum_sched = np.concatenate([[0.0], np.cumsum(x["S"])])
    err_b = err_p = 0.0
    imp = np.zeros(n); exp = np.zeros(n); dis_a = np.zeros(n); P_a = np.zeros(n)
    for i in range(n):
        j = horizon_end(i, x["hour"], n)
        steps = np.arange(1, j - i + 1)
        base_fc = x["base_fc"][i:j] + err_b * phi ** steps
        pv_fc = np.clip(x["pv_fc"][i:j] + err_p * phi ** steps, 0, None)
        st = lp.State(E=E, Z=Z, soc=soc, peak=peak)
        o = lp.solve(base_fc, pv_fc, x["price"][i:j], x["S"][i:j], st, f, g, shift_k, thermal_flex,
                     peak_floor=peak_floor, base_cum=cum_sched[i], e_ref=e_ref)
        P, ch, dis, q = o["P"][0], o["ch"][0], o["dis"][0], o["q"][0]
        ch = min(ch, (g.batt_mwh - soc) / g.eta_b) if g.batt_mwh else 0.0
        dis = min(dis, (soc - g.soc_min * g.batt_mwh) * g.eta_b) if g.batt_mwh else 0.0
        net = x["base"][i] - x["pv"][i] + P + ch - dis
        cap = max(o["peak"], peak)
        if net > cap and g.batt_mwh:                       # local peak guard with the battery
            cut = min(ch, net - cap); ch -= cut; net -= cut
            extra = min(net - cap, g.batt_mw - dis, (soc - g.soc_min * g.batt_mwh) * g.eta_b - dis)
            if extra > 0:
                dis += extra; net -= extra
        soc = soc + g.eta_b * ch - dis / g.eta_b
        E = E * (1 - f.loss_slope) + f.eta * P - q - f.loss_const
        E = float(np.clip(E, 0.0, f.e_max)) if thermal_flex else e_ref
        Z += q
        imp[i], exp[i] = max(net, 0.0), max(-net, 0.0)
        if x["price"][i] < 0:
            exp[i] = 0.0
        dis_a[i], P_a[i] = dis, P
        peak = max(peak, imp[i])
        err_b = x["base"][i] - x["base_fc"][i]
        err_p = x["pv"][i] - x["pv_fc"][i]
    b = bill(x, imp, exp, dis_a, peak, g)
    return {**b, "flows": {"imp": imp, "exp": exp, "P": P_a, "dis": dis_a}}

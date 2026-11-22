"""All runs: year cases (MPC with forecasts and with perfect forecasts), sensitivities on a 28-day window, storage comparison.

    python -m furnaceflex.run
"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from . import sim, storage
from .config import Furnace, Microgrid

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results"
WINDOW = slice(24 * 245, 24 * 245 + 24 * 28)   # 28 days from about 1 Feb 2017 (index in the test year)


def run_case(name, f, g, shift_k, thermal, perfect_fc, window=None, floor=False):
    try:
        return _run_case(name, f, g, shift_k, thermal, perfect_fc, window, floor)
    except Exception as e:   # a failed case must not stop the others
        return {"case": name, "error": str(e)[:200]}


def _run_case(name, f, g, shift_k, thermal, perfect_fc, window=None, floor=False):
    x = sim.load_inputs(g, f)
    if window is not None:
        n = len(x["price"])
        x = {k: (v[window] if hasattr(v, "__len__") and len(v) == n else v) for k, v in x.items()}
    if perfect_fc:
        x["base_fc"], x["pv_fc"] = x["base"], x["pv"]
    r = sim.mpc(x, f, g, shift_k=shift_k, thermal_flex=thermal, peak_floor=x["train_peak_floor"] if floor else 0.0)
    keep = {k: v for k, v in r.items() if k != "flows"}
    fl = r["flows"]
    keep.update({"floor_mw": x["train_peak_floor"] if floor else 0.0, "case": name, "furnace_mwh": float(fl["P"].sum()), "hours": len(fl["P"])})
    return keep


def main():
    RES.mkdir(exist_ok=True)
    f, g0 = Furnace(), Microgrid()
    gb = replace(g0, batt_mwh=2.0, batt_mw=1.0)
    year = [
        ("A no flexibility (furnace follows production)", f, g0, 0, False, False),
        ("B thermal window", f, g0, 0, True, False),
        ("C thermal window + production shift 2 h", f, g0, 2, True, False),
        ("D thermal window + shift 2 h + battery 1 MW / 2 MWh", f, gb, 2, True, False),
        ("E battery only", f, gb, 0, False, False),
        ("B thermal window, perfect forecast", f, g0, 0, True, True),
        ("D thermal + shift + battery, perfect forecast", f, gb, 2, True, True),
    ]
    out = Parallel(n_jobs=min(7, 7), backend="loky")(delayed(run_case)(*a) for a in year)
    df = pd.DataFrame(out)
    base = df.loc[0, "total_eur"]
    df["saving_eur"] = base - df["total_eur"]
    df.to_csv(RES / "year_cases.csv", index=False)
    print(df.round(0).to_string(), flush=True)

    sweeps = []
    for dc in (0.0, 50.0, 100.0, 200.0):
        for nm, ff, gg, k, th in (("none", f, replace(g0, demand_charge=dc), 0, False), ("thermal+shift2", f, replace(g0, demand_charge=dc), 2, True)):
            sweeps.append((f"demand_charge={dc:.0f} {nm}", ff, gg, k, th, True, WINDOW))
    for cap in (9.0, 7.0, 6.0):
        for nm, ff, gg, k, th in (("none", f, replace(g0, import_limit=cap), 0, False), ("thermal+shift2", f, replace(g0, import_limit=cap), 2, True)):
            sweeps.append((f"import_limit={cap:.1f} {nm}", ff, gg, k, th, True, WINDOW))
    for mult in (0.5, 2.0):
        sweeps.append((f"heat_capacity x{mult} thermal", replace(f, heat_cap=f.heat_cap * mult), g0, 0, True, True, WINDOW))
    for k in (1, 4):
        sweeps.append((f"shift {k} h thermal", f, g0, k, True, True, WINDOW))
    out = Parallel(n_jobs=7, backend="loky")(delayed(run_case)(*a) for a in sweeps)
    sw = pd.DataFrame(out)
    sw.to_csv(RES / "sensitivities_28_days.csv", index=False)
    print(sw.round(0).to_string(), flush=True)

    sc = storage.compare()
    sc.to_csv(RES / "storage_comparison.csv", index=False)
    print(sc.round(2).to_string())


if __name__ == "__main__":
    main()


def floor_cases():
    """Cases with a peak floor taken from the training months (as in de-site-energy-management)."""
    f, g0 = Furnace(), Microgrid()
    gb = replace(g0, batt_mwh=2.0, batt_mw=1.0)
    cases = [
        ("B thermal window, peak floor", f, g0, 0, True, False, None, True),
        ("C thermal window + shift 2 h, peak floor", f, g0, 2, True, False, None, True),
        ("D thermal + shift 2 h + battery, peak floor", f, gb, 2, True, False, None, True),
        ("E battery only, peak floor", f, gb, 0, False, False, None, True),
    ]
    out = Parallel(n_jobs=4, backend="loky")(delayed(run_case)(*a) for a in cases)
    df = pd.DataFrame(out)
    base = pd.read_csv(RES / "year_cases.csv").loc[0, "total_eur"]
    df["saving_eur"] = base - df["total_eur"]
    df.to_csv(RES / "year_cases_peak_floor.csv", index=False)
    print(df.round(0).to_string(), flush=True)


def limit_cases():
    """Lower grid connection limits on the 28-day window: the inflexible plant becomes infeasible, the flexible one may not."""
    from .run import WINDOW  # noqa: F401  (same module; kept explicit)
    f, g0 = Furnace(), Microgrid()
    cases = []
    for cap in (5.5, 5.0, 4.5):
        cases.append((f"import_limit={cap:.1f} none", f, replace(g0, import_limit=cap), 0, False, True, WINDOW))
        cases.append((f"import_limit={cap:.1f} thermal+shift2", f, replace(g0, import_limit=cap), 2, True, True, WINDOW))
    out = Parallel(n_jobs=6, backend="loky")(delayed(run_case)(*a) for a in cases)
    df = pd.DataFrame(out)
    df.to_csv(RES / "import_limit_28_days.csv", index=False)
    print(df.round(0).to_string(), flush=True)

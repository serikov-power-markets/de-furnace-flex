"""Transfer to other industrial duties: the same micro-grid and day-ahead MPC with other thermal processes.

Each duty is the same model (stored heat inside a temperature window, production schedule, connection limit, demand charge)
with other ASSUMED parameters; none comes from a plant. It tests whether the finding of the furnace (energy saving is robust,
the demand charge depends on the forecast error at the peak, production flexibility is worth more than thermal mass) holds when
the thermal mass, the window and the working pattern change. 28-day window with forecasts and with perfect forecasts.

    python -m furnaceflex.transfer
"""
from __future__ import annotations

from dataclasses import replace

import pandas as pd
from joblib import Parallel, delayed

from .config import Furnace, Microgrid
from .run import RES, WINDOW, run_case

DUTIES = {
    # name: furnace parameters (all assumed)
    "reheating furnace (base)": Furnace(),
    "aluminium holding furnace, three shifts on weekdays": Furnace(p_max=2.5, t_min=700.0, t_max=760.0, heat_cap=0.03, ua=0.00044, q_prod=1.5, q_max=2.0, shift_start=0, shift_end=24),
    "heat treatment line, one shift": Furnace(p_max=3.5, t_min=850.0, t_max=900.0, heat_cap=0.06, ua=0.0004, q_prod=2.0, q_max=3.0),
    "ceramic kiln, two shifts": Furnace(p_max=4.0, t_min=950.0, t_max=1050.0, heat_cap=0.05, ua=0.0005, q_prod=2.5, q_max=3.5, shift_start=6, shift_end=22),
}


def main():
    g0 = Microgrid()
    cases = []
    for name, f in DUTIES.items():
        for tag, k, th, pf in (("none", 0, False, False), ("thermal window", 0, True, False), ("thermal + shift 2 h", 2, True, False),
                               ("none, perfect forecast", 0, False, True), ("thermal + shift 2 h, perfect forecast", 2, True, True)):
            cases.append((f"{name} | {tag}", f, g0, k, th, pf, WINDOW))
    out = Parallel(n_jobs=6, backend="loky")(delayed(run_case)(*a) for a in cases)
    df = pd.DataFrame(out)
    df["duty"] = df["case"].str.split(" \| ").str[0]
    df["variant"] = df["case"].str.split(" \| ").str[1]
    base = df[df.variant == "none"].set_index("duty")["total_eur"]
    base_pf = df[df.variant == "none, perfect forecast"].set_index("duty")["total_eur"]
    df["saving_eur"] = [base[d] - t if "perfect" not in v else base_pf[d] - t for d, v, t in zip(df.duty, df.variant, df.total_eur)]
    df.to_csv(RES / "transfer_28_days.csv", index=False)
    print(df[["duty", "variant", "total_eur", "saving_eur", "peak_mw"]].round(1).to_string() if "peak_mw" in df else df.round(1).to_string())


if __name__ == "__main__":
    main()

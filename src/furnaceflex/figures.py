"""Figures from the result tables."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RES, FIG = ROOT / "results", ROOT / "figures"
FIG.mkdir(exist_ok=True)

y = pd.read_csv(RES / "year_cases.csv")
base = y.iloc[0]
y["energy_saving"] = base.energy_eur - y.energy_eur
y["demand_saving"] = base.demand_eur - y.demand_eur
y["wear"] = -y.wear_eur
y = y.iloc[1:]
fig, ax = plt.subplots(figsize=(7.5, 3.8))
lab = [c.split(",")[0][:48] + (" (perfect fc.)" if "perfect" in c else "") for c in y.case]
ax.barh(lab, y.energy_saving / 1e3, label="energy and export")
ax.barh(lab, y.demand_saving / 1e3, left=y.energy_saving.clip(lower=0) / 1e3, label="demand charge")
ax.axvline(0, color="k", lw=0.6)
ax.set_xlabel("Saving against the inflexible furnace, thousand EUR per year")
ax.legend()
fig.tight_layout(); fig.savefig(FIG / "savings_by_case.png", dpi=150); plt.close(fig)

s = pd.read_csv(RES / "storage_comparison.csv")
fig, axes = plt.subplots(1, 2, figsize=(8, 3.3), sharey=True)
for ax, (duty, g) in zip(axes, s.groupby("duty", sort=False)):
    ax.barh(g.technology.str.split(r" \(", regex=True).str[0], g.cost_per_mwh_delivered)
    ax.set_xscale("log"); ax.set_title(duty.split(":")[0], fontsize=9); ax.set_xlabel("EUR per MWh delivered (log)")
fig.tight_layout(); fig.savefig(FIG / "storage_cost.png", dpi=150); plt.close(fig)

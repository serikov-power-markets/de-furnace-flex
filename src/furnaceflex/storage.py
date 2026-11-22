"""Storage comparison on one scheme: cost per MWh delivered for two duties.

Parameters are order-of-magnitude assumptions (data/sources.csv). Two values come from the Danish Energy Agency
technology brief on Carnot batteries and high-temperature storage (Feb 2025): round-trip efficiency 30% for a
molten-salt Carnot battery and 10% for hot rock, and a storage cost of hot rock of one seventh of molten salt per MWh;
the brief says these costs are subject to significant uncertainty. Supercapacitor and molten-iron values are
assumptions from the open literature range and are not catalogue data.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .config import Microgrid


@dataclass(frozen=True)
class Tech:
    name: str
    capex_mw: float        # EUR per kW of power (charge and discharge)
    capex_mwh: float       # EUR per kWh of energy capacity
    rte: float             # round trip (electricity in to useful energy out)
    loss_day: float        # share of the content lost per day while stored
    life: int              # years
    opex: float            # share of capex per year
    output: str            # "electricity" or "process heat"


TECHS = [
    Tech("Lithium-ion battery", 100.0, 200.0, 0.90, 0.0005, 15, 0.02, "electricity"),
    Tech("Hydrogen (electrolyser, store, fuel cell)", 1800.0, 15.0, 0.35, 0.0002, 20, 0.03, "electricity"),
    Tech("Supercapacitor", 300.0, 10000.0, 0.95, 0.20, 20, 0.01, "electricity"),
    Tech("Molten-iron sensible heat store (heat out)", 150.0, 40.0, 0.80, 0.02, 25, 0.02, "process heat"),
]

DUTIES = {
    "power duty: 1 MW for 0.5 h, 250 days a year": dict(mw=1.0, mwh=0.5, days=250, hold_h=1.0),
    "energy duty: 8 MWh a day, 330 days a year": dict(mw=2.0, mwh=8.0, days=330, hold_h=12.0),
}


def annuity(rate: float, years: int) -> float:
    return rate / (1 - (1 + rate) ** (-years))


def compare(rate: float = 0.06, energy_price: float = 60.0) -> pd.DataFrame:
    """Cost per MWh delivered. Energy to charge = delivered / rte (+ standby loss over the hold time);
    charging energy is valued at `energy_price` EUR/MWh (average charging price, assumed)."""
    rows = []
    for dname, d in DUTIES.items():
        for t in TECHS:
            hold_loss = min(1.0, t.loss_day * d["hold_h"] / 24.0)
            # content must cover the delivery after the loss during holding
            e_cap = d["mwh"] / (1 - hold_loss)
            capex = t.capex_mw * 1000 * d["mw"] + t.capex_mwh * 1000 * e_cap
            ann = capex * (annuity(rate, t.life) + t.opex)
            delivered = d["mwh"] * d["days"]
            charge_energy = delivered / (t.rte * (1 - hold_loss))
            energy_cost = charge_energy * energy_price
            total = ann + energy_cost
            rows.append({"duty": dname, "technology": t.name, "capex_meur": capex / 1e6,
                         "annual_capital_and_om_keur": ann / 1e3, "charging_energy_cost_keur": energy_cost / 1e3,
                         "cost_per_mwh_delivered": total / delivered,
                         "capital_share": ann / total, "usable_after_hold_pct": 100 * (1 - hold_loss)})
    return pd.DataFrame(rows)

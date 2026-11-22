"""Assumed parameters of the furnace, the micro-grid and the tariff. All values are illustrative assumptions
(see data/sources.csv); none comes from a plant. Units: MW, MWh, K, EUR."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Furnace:
    p_max: float = 5.0            # MW electric rating of the reheating furnace
    eta: float = 0.90             # electric heat input to heat in the furnace (resistive heating)
    t_min: float = 1150.0         # deg C, lower end of the allowed charge temperature window
    t_max: float = 1250.0         # deg C, upper end
    t_amb: float = 20.0           # deg C
    heat_cap: float = 0.08        # MWh per K, thermal mass of charge, walls and lining that follows the temperature
    ua: float = 0.00062           # MW per K, loss coefficient (about 0.7 MW at 1150 deg C)
    q_prod: float = 3.0           # MW of useful process heat to the product while producing (about 9 t/h at 1.2 GJ/t)
    q_max: float = 4.5            # MW maximum useful heat to the product (throughput limit, used when production may shift)
    shift_start: int = 6          # production hours (local): weekdays 06:00 to 22:00
    shift_end: int = 22

    @property
    def e_max(self) -> float:     # MWh that can be stored in the temperature window
        return self.heat_cap * (self.t_max - self.t_min)

    @property
    def loss_const(self) -> float:    # MW loss at the lower window temperature
        return self.ua * (self.t_min - self.t_amb)

    @property
    def loss_slope(self) -> float:    # per hour, share of the stored energy above the lower temperature that is lost
        return self.ua / self.heat_cap


@dataclass(frozen=True)
class Microgrid:
    load_scale: float = 10.0      # the metered Konstanz site load is scaled to stand for the rest of the plant
    pv_kwp: float = 2000.0
    batt_mwh: float = 0.0
    batt_mw: float = 0.0
    eta_b: float = 0.95           # one way
    soc_min: float = 0.1
    import_limit: float = 9.0     # MW grid connection
    export_limit: float = 3.0
    adder: float = 0.15           # EUR per kWh on imports on top of the day-ahead price (as in de-site-energy-management)
    demand_charge: float = 100.0  # EUR per kW and year of the peak import
    wear: float = 0.03            # EUR per kWh discharged

import numpy as np
import pytest

from furnaceflex import lp, storage
from furnaceflex.config import Furnace, Microgrid

f = Furnace()


def _inputs(H=48, flat_price=False):
    base = np.full(H, 1.0)
    pv = np.zeros(H)
    price = np.full(H, 40.0) if flat_price else np.r_[np.full(24, 70.0), np.full(24, 25.0)][:H]
    S = lp.schedule(np.ones(H), np.arange(H) % 24, f)
    st = lp.State(E=0.5 * f.e_max, Z=0.0, soc=0.0, peak=0.0)
    return base, pv, price, S, st


def test_window_energy_and_balance():
    base, pv, price, S, st = _inputs()
    g = Microgrid()
    o = lp.solve(base, pv, price, S, st, f, g, 0, True)
    assert o["E"].min() >= -1e-9 and o["E"].max() <= f.e_max + 1e-9
    # furnace balance: E_t = E_{t-1}(1-slope) + eta P - q - loss_const
    E_prev = np.r_[st.E, o["E"][:-1]]
    resid = o["E"] - (E_prev * (1 - f.loss_slope) + f.eta * o["P"] - o["q"] - f.loss_const)
    assert np.abs(resid).max() < 1e-6
    # grid balance
    assert np.abs(o["imp"] - o["exp"] - o["cur"] - o["P"] - base + pv).max() < 1e-6


def test_flexibility_never_costs_more():
    base, pv, price, S, st = _inputs()
    g = Microgrid()
    c0 = lp.solve(base, pv, price, S, st, f, g, 0, False)["objective"]
    c1 = lp.solve(base, pv, price, S, st, f, g, 0, True)["objective"]
    c2 = lp.solve(base, pv, price, S, st, f, g, 2, True)["objective"]
    assert c1 <= c0 + 1e-6 and c2 <= c1 + 1e-6


def test_product_heat_delivered_and_shift_bounds():
    base, pv, price, S, st = _inputs()
    o = lp.solve(base, pv, price, S, st, Furnace(), Microgrid(), 2, True)
    assert o["q"].sum() == pytest.approx(S.sum(), rel=1e-6)
    cs, cq = np.cumsum(S), np.cumsum(o["q"])
    lo = np.r_[np.zeros(2), cs[:-2]]
    hi = np.r_[cs[2:], np.full(2, cs[-1])]
    assert np.all(cq >= lo - 1e-6) and np.all(cq <= hi + 1e-6)


def test_import_limit_respected():
    base, pv, price, S, st = _inputs()
    g = Microgrid(import_limit=6.0)
    o = lp.solve(base, pv, price, S, st, f, g, 0, True)
    assert o["imp"].max() <= 6.0 + 1e-9


def test_storage_table():
    t = storage.compare()
    assert set(t.technology) == {x.name for x in storage.TECHS}
    p = t[t.duty.str.startswith("power")].set_index("technology").cost_per_mwh_delivered
    e = t[t.duty.str.startswith("energy")].set_index("technology").cost_per_mwh_delivered
    assert p["Supercapacitor"] < e["Supercapacitor"] * 50  # sanity: finite numbers
    assert (t.cost_per_mwh_delivered > 0).all()

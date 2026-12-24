# What is an electric industrial furnace worth as a flexible load?

Research study: a 5 MW electric reheating furnace in a micro-grid with PV and a battery behind one grid connection, scheduled day-ahead under day-ahead prices and a demand charge, and a comparison of battery, hydrogen, supercapacitor and molten-iron heat storage on two duties. It builds on the hourly data, forecasts and tariff of [de-site-energy-management](https://github.com/serikov-power-markets/de-site-energy-management) (a metered factory in Konstanz, scaled), used as a package dependency. **The furnace, its production schedule, the PV size, the battery and all storage parameters are assumptions** (`data/sources.csv`); there is no plant data and no validation at a plant. The study shows the mechanism and orders of magnitude, not the value for a real furnace.

## Question
What is an electric furnace worth as a flexible load under day-ahead prices and a demand charge, and which storage type fits which duty?

## Model
- **Furnace** (`src/furnaceflex/lp.py`): heat balance E_t = E_(t-1)(1 - ua/C) + eta P_t - q_t - ua (T_min - T_amb); the stored heat E is the heat between the temperature limits 1150 and 1250 C (0.08 MWh per K, 8 MWh); loss 0.7 MW at 1150 C; electric rating 5 MW; product heat 3 MW on weekdays 06-22. The temperature window is a hard limit (the product quality limit). Production can also be shifted by up to k hours (cumulative delivered heat between the schedule k hours back and ahead, up to 4.5 MW). Ramp limits and the time structure inside the hour are not modelled.
- **Micro-grid**: furnace, the scaled site load (x10), PV 2 MWp (scaled from the metered profile), optional battery 1 MW / 2 MWh, grid import limit 9 MW, export limit 3 MW, curtailment. Islanding is not modelled.
- **Day-ahead MPC** (HiGHS): every hour a linear program to the end of the day, or of the next day from 13:00 when the next day's prices are known; the first hour is carried out with realised load and PV; forecasts are the gradient-boosting forecasts with ERA5 weather from the site study, corrected by the last error. Test year 1 June 2016 to 31 May 2017, tariff as in the site study (import adder 0.15 EUR/kWh, demand charge 100 EUR per kW of the annual peak).

## Results, test year (EUR per year; the inflexible furnace pays 5,396,832: energy 4,782,204, demand charge 614,627)
| Case | Saving | Energy | Demand charge | Peak (MW) |
|---|---|---|---|---|
| B thermal window, ML forecast | 21,282 | 106,660 | -85,378 | 7.0 |
| C thermal window + production shift 2 h | 81,409 | 151,007 | -69,597 | 7.0 |
| D C + battery 1 MW / 2 MWh | 82,412 | 153,286 | -69,236 | 7.0 |
| E battery only | 18,594 | 4,564 | 16,141 | 6.0 |
| B with perfect forecast (bound) | 222,918 | 96,054 | 126,865 | 5.0 |
| D with perfect forecast (bound) | 204,964 | 153,568 | 52,969 | 6.0 |
| B / C / D / E with a peak floor from the training months | 21,362 / 81,558 / 82,691 / 32,779 | | | 7.0 / 7.0 / 7.0 / 6.0 |

(Peaks rounded to whole MW as in `results/year_cases.csv`; the inflexible peak is 6.0 MW.)

- **The energy saving is robust, the demand charge is not.** The thermal window saves 107 thousand EUR of energy cost (2.2%) and the 2-hour shift 151 thousand (3.2%). With forecasts, the flexible furnace raises the annual peak from 6 to 7 MW because the plan fills the window in cheap hours and a forecast error on a workday lands on top of it, which costs 70-85 thousand EUR of demand charge. With perfect forecasts the same window lowers the peak to 5 MW and saves 223 thousand EUR in all, 57% of it from the demand charge. This is the finding of the site study again: the forecast error at the peak decides how much of the demand charge is kept.
- **Production flexibility is worth more than the thermal mass.** Moving production by 2 hours adds 60 thousand EUR on top of the thermal window (81 against 21 thousand).
- **A battery adds little once the furnace is flexible** (1 thousand EUR for D against C), and a 1 MW / 2 MWh battery alone saves 19-33 thousand EUR.
- **The rolling day-ahead MPC is not an optimum.** D with perfect forecasts saves less than B with perfect forecasts (205 against 223 thousand EUR): the plan does not look beyond the day, so the order in which the annual peak is set matters. A year-long optimisation (one LP) did not solve in reasonable time with the solver settings used and was dropped.
- **Sensitivities on a 28-day window** (`results/sensitivities_28_days.csv`, perfect forecasts, one annual demand charge applied to the window's peak): the energy saving of the flexible furnace is 14 to 15 thousand EUR in the window (3.5 to 3.7%) at every demand charge level; the demand-charge part varies from run to run with the order of peaks (demand charge 506 thousand EUR at 0.5x heat capacity against 415 thousand at 2x), so only the energy part is read as a result. Grid connection limits of 5.5 MW and lower are infeasible for the inflexible and the flexible plant alike (`results/import_limit_28_days.csv`).

## Storage comparison on one scheme (`results/storage_comparison.csv`)
Cost per MWh delivered with 6% interest, charging energy at 60 EUR/MWh, storage losses over the hold time.

| Technology | Power duty: 1 MW for 0.5 h, 250 days | Energy duty: 8 MWh a day, 330 days |
|---|---|---|
| Lithium-ion battery | 263 | 151 |
| Hydrogen (electrolyser, store, fuel cell) | 1,866 | 337 |
| Supercapacitor | 4,217 | 3,364 |
| Molten-iron sensible heat store (heat out) | 209 | 99 |

Heat out and electricity out are different products: the heat store serves a furnace directly and is not a substitute for electricity. Supercapacitors cost most per MWh on both duties because the duties are energy-light; their value is cycle life and response time, which this table does not price (a duty of many cycles per day would). Cycle limits of the batteries are not enforced. From the Danish Energy Agency brief on Carnot batteries and high-temperature storage (Feb 2025) only these facts are used: round-trip efficiency 30% for a molten-salt and 10% for a hot-rock Carnot battery, hot-rock storage cost one seventh of molten salt per MWh, with large uncertainty. All other values are assumptions.

![Savings by case](figures/savings_by_case.png)
![Storage cost](figures/storage_cost.png)

## Transfer to other industrial duties (`src/furnaceflex/transfer.py`, `results/transfer_28_days.csv`)

The same micro-grid and day-ahead MPC with three other thermal processes whose parameters are **assumed** (aluminium holding furnace on three shifts, heat treatment line on one shift, ceramic kiln on two shifts; windows 60, 50 and 100 K, thermal mass 0.03 to 0.06 MWh per K, rating 2.5 to 4 MW). 28 days from 1 February 2017, with forecasts and with perfect forecasts; the annual demand charge of 100 EUR per kW is applied once to the peak of the window, as in the sensitivities above. Columns: energy cost saving of the thermal window and of the window plus a 2-hour production shift (percent of the inflexible energy cost, with forecasts); peak import of the inflexible plant and of the flexible plant with forecasts (MW, rounded); change of the demand charge with forecasts and with perfect forecasts (thousand EUR, plus is dearer).

| Duty | Energy saving, window / window + shift (%) | Peak (MW) | Demand charge, forecasts | Demand charge, perfect forecasts |
|---|---|---|---|---|
| reheating furnace (base) | 2.3 / 3.5 | 6 to 7 | +85 | -34 |
| aluminium holding furnace, three shifts on weekdays | 1.1 / 1.9 | 4 to 4 | +49 | -75 |
| heat treatment line, one shift | 1.5 / 2.7 | 4 to 5 | +90 | -30 |
| ceramic kiln, two shifts | 2.0 / 3.3 | 5 to 6 | +68 | -33 |

Reading: in all four duties the energy saving is positive (1.9 to 3.5% with the 2-hour shift), the demand charge rises with forecasts because the forecast error lands on top of a plan that fills the window in cheap hours (the peak rises by 0.5 to 1 MW), and with perfect forecasts it falls. So the finding of the furnace transfers to these duties; it is a statement about the structure of the problem, not about any plant. Production flexibility adds 0.8 to 1.2 points of energy saving on top of the thermal window, as in the year run of the furnace (1.0 point), so that ranking transfers too on this window. All parameters of the three duties are assumptions without a source; no plant of these industries was measured.

## Limits
- Everything about the furnace and the storage is assumed. Specific energy of reheating, about 1.0 to 2.2 GJ per tonne in the open literature, is only the order of magnitude behind the 3 MW of product heat; it was not checked against the papers' tables. There is no validation at a plant, and the transfer to other duties uses assumed parameters only.
- The site data are one small factory in 2016-2017, scaled; prices are those years' (the 2022 price level is not represented). ERA5 stands in for a weather forecast, so the weather forecasts are optimistic.
- Hourly resolution: the demand charge on 15-minute data would be higher.
- One test year, one run per case, no confidence intervals.

## Run
```
pip install -e ../de-site-energy-management   # or the published repository
pip install -e .
python -m furnaceflex.run                      # about 40 minutes on 7 processes
python -c "from furnaceflex.run import floor_cases, limit_cases; floor_cases(); limit_cases()"
python -m furnaceflex.figures
pytest
```

Code: MIT licence. Data keep the licences of their sources.

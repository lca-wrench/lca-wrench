# Validation

Every number LCA Wrench shows comes from its own engine (see [calculation.md](calculation.md)). Two things check it:

1. **`scripts/validate.py`**, which anyone can rerun on the free BAFU 2025 data. It starts the app, asks it through
   its HTTP API the way the browser does, and compares the answers with
   - plain **bw2calc** on the same project, and
   - an **independent solver** in the script itself: it reads the nodes and exchange rows straight from the project's
     SQLite file, builds the technosphere matrix A and the biosphere matrix B and solves with scipy (with iterative
     refinement). It shares no code with LCA Wrench's engine and does not use Brightway's processed matrices.
2. **The test suite** (`tests/`), which runs in CI on every change. It compares the engine with bw2calc on samples of
   activities and methods, own models, calculation setups, working copies and Monte Carlo runs with the same seed.

```bash
.venv/bin/python scripts/validate.py --output validation-report.md
```

The script works in a temporary copy of the project (`lca-wrench-validation`, deleted at the end) and never writes to
`bafu-2025`.

## Results

Output of `scripts/validate.py` (relative gap = |a − b| / max(|a|, |b|)), on the same data on every platform:
BAFU-2025-v2 from files.brightway.dev with 11,747 activities, 2,678 elementary flows, 113,945 entries in A and 274,766
in B. Versions besides bw2data: bw2calc 2.5.0, numpy 2.5.4, scipy 1.18.1, Python 3.12.

### Runs

| Platform | Date | LCA Wrench | bw2data | Outcome |
|---|---|---|---|---|
| macOS, Darwin arm64, Python 3.12.11 | 2026-11-17 | 0.1.0 | 4.7 | All cases within the bounds below; independent solver residual 2.2e-15 after refinement |
| Linux x86_64, Python 3.12.16 | 2026-11-19 | 0.1.1 candidate (version string still 0.1.0) | 4.8 | Same; residual 2.1e-15 |
| Windows AMD64, Python 3.12.12 | 2026-11-19 | pre-release (version string 0.1.0) | 4.8 | Same values as on Linux. At the end the script could not delete its temporary project copy (WinError 32: its own bw2calc objects still held Brightway's files; the script deletes the copy after them since 0.2.0) |
| Windows AMD64, Python 3.12.12 | 2026-12-07 | 0.2.0 candidate (4a471b7) | 4.8 | All cases within the bounds below; residual 3.1e-15 |
| Windows AMD64, Python 3.12.12 | 2026-12-09 | 0.2.0 candidate (18798a8) | 4.8 | The values of 4a471b7 in every case; residual 3.1e-15 |
| macOS, Darwin arm64, Python 3.12.12 | 2026-12-07 | 0.2.0 candidate (64b47f5) | 4.8 | All cases within the bounds below; residual 1.8e-15 |
| macOS, Darwin arm64, Python 3.12.12 | 2026-12-13 | 0.2.0, `main` at 7d8be0f (all of 0.2.0 merged) | 4.8 | The values of 64b47f5 in every case; residual 1.8e-15 |

> The 0.2.0 rows are runs of release candidates (4a471b7 and 18798a8 on Windows, 64b47f5 on macOS). Between them the
> engine got a second way to solve (`LeafLU` in `lca_wrench/engine.py`, for matrices where many columns draw on
> input-free activities, as REX's do); the BAFU data does not take it, and the values on 18798a8 are those of 4a471b7
> in every case. `tests/test_engine.py` checks `LeafLU` against SuperLU. If the release commit changes the calculation
> after them, rerun `scripts/validate.py --output validation-report.md` on it (a minute or two) and replace the rows.
> `main` at 20c0653 (#7 and #9 merged) leaves the static calculation of 18798a8 as it is: since then `engine.py`,
> `analysis.py` and `service.py` gained only the climate over time (a calculation of its own), the supply chain
> tree started at a process further down and the check for changes from outside; the lock only added
> dynamic_characterization and the packages it needs.
> `main` at 7d8be0f, with everything of 0.2.0 merged (#10, #11, HESTIA in #8, the common methods' units in #12), gives
> the values of 64b47f5 in every case on macOS: the column "macOS, 0.2.0" below holds for both. The release commit
> changes only the date and the docs after it.
> (0.1.1 was not released; its Mac run was reported as passing, but its report never came in.)

### Largest relative gap per case

| Case | Compared | Values | macOS, 0.1.0, bw2data 4.7 | Linux, bw2data 4.8 | Windows, bw2data 4.8 | Windows, 0.2.0, bw2data 4.8 | macOS, 0.2.0, bw2data 4.8 |
|---|---|---:|---:|---:|---:|---:|---:|
| Scores: 4 products × 23 methods, methods as stored | LCA Wrench (HTTP) vs bw2calc | 92 | 2.3e-09 | 2.7e-09 | 2.7e-09 | 3.6e-09 | 4.0e-09 |
| Scores: 4 products × 23 methods, methods as stored | LCA Wrench vs independent solver, amounts rounded to float32 | 92 | 4.5e-08 | 4.5e-08 | 4.5e-08 | 4.5e-08 | 4.5e-08 |
| Scores: 4 products × 23 methods, methods as stored | bw2calc vs independent solver, amounts rounded to float32 | 92 | 4.5e-08 | 4.5e-08 | 4.5e-08 | 4.5e-08 | 4.5e-08 |
| Scores: 4 products × 23 methods, methods as stored | LCA Wrench vs independent solver, amounts as in SQLite (float64) | 92 | 1.9e-07 | 1.9e-07 | 1.9e-07 | 1.9e-07 | 1.9e-07 |
| Contributions by activity and by flow add up to the score | sum of the parts vs score | 168 | 1.7e-15 | 2.1e-15 | 2.1e-15 | 1.4e-15 | 1.7e-15 |
| Inventory of 250 tkm lorry transport: 2147 flows | LCA Wrench vs bw2calc | 1242 | 4.0e-08 | 1.3e-08 | 1.3e-08 | 5.7e-09 | 8.5e-09 |
| Inventory of 250 tkm lorry transport: 2147 flows | LCA Wrench vs independent solver (float32) | 1242 | 5.6e-08 | 5.6e-08 | 5.6e-08 | 5.6e-08 | 5.6e-08 |
| Calculation setup, 4 products × 4 methods | every cell vs bw2calc | 16 | 6.1e-11 | 1.3e-11 | 1.3e-11 | 1.2e-11 | 6.1e-11 |
| The app's own cross-check on that setup (relative to the gross impact) | ok | 16 | 6.1e-11 | 1.3e-11 | 1.3e-11 | 1.2e-11 | 6.1e-11 |
| Own model on the background (“E-bike, assembled”, 5 activities) | LCA Wrench vs bw2calc | 2 | 2.1e-08 | 2.1e-08 | 2.1e-08 | 2.1e-08 | 2.1e-08 |
| Own model on the background (“E-bike, assembled”, 5 activities) | LCA Wrench vs independent solver (float32) | 2 | 2.1e-08 | 2.1e-08 | 2.1e-08 | 2.1e-08 | 2.1e-08 |
| Completed factors: 4 products × 22 methods, and UBP total = sum of the categories | LCA Wrench vs independent solver with its own completion (float32) | 92 | 2.2e-08 | 2.2e-08 | 2.2e-08 | 2.2e-08 | 2.2e-08 |

bw2data 4.7 and 4.8 give the same picture: the gaps differ only in the last digits of numbers near the solvers'
precision (in both directions), and the cases that compare with the independent solver are identical.

## Reading the results

- **LCA Wrench against bw2calc** agrees to about 1e-9 on scores and 4e-8 on single inventory flows. Both read the
  same processed matrices; the small differences come from the solvers (LCA Wrench refines every solution
  iteratively, bw2calc solves once).
- **Against the independent solver**, gaps of up to about 6e-8 remain whether the amounts are rounded to float32 or
  not, and they are the same for bw2calc and LCA Wrench. Brightway stores exchange amounts and characterization
  factors in its processed matrices as **float32** (about 7 significant digits); the independent solver reads the
  amounts from SQLite in full precision. With the amounts in full precision (float64) the gap is larger (1.9e-7), which
  shows that it comes from the stored precision, not from the solvers. Results are therefore meaningful to about 6–7
  significant digits; where large flows cancel, fewer digits are meaningful.
- **Contributions** by activity and by flow add up to the score to rounding (1.7e-15).
- **Completed factors** (see [completed-factors.md](completed-factors.md)): the completion rule is implemented a
  second time in the script, from the SQLite rows; LCA Wrench with the completion switched on agrees with it, and the
  UBP total stays the sum of its 21 categories. The number of factors added per method is the same in both
  implementations.

## What the test suite enforces

Tolerances in `tests/` against plain bw2calc (relative unless noted):

| What | Test | Tolerance |
|---|---|---|
| Unit scores of sampled BAFU 2025 activities, 3 methods | `tests/test_service.py` | 1e-9 |
| Engine against a refined full solve, own models with loops and credits | `tests/test_engine.py` | 1e-12 of the gross impact |
| Engine against bw2calc, own models | `tests/test_engine.py` | 1e-7 of the gross impact |
| BAFU 2026 with EF 3.1 against bw2calc's solution refined to a zero residual | `tests/test_bafu2026.py` | 1e-9 |
| BAFU 2026 with EF 3.1 against bw2calc's single solve | `tests/test_bafu2026.py` | 1e-6 (see below) |
| Monte Carlo iterations against a bw2calc loop with the same seed | `tests/test_montecarlo.py` | 1e-8 |
| Contributions add up to the score | `tests/test_service.py`, `tests/test_engine.py` | 1e-9 |
| Completed factors: cross-check in both modes | `tests/test_completion.py` | 1e-8 of the gross impact |
| Factors by location against an independent calculation from bw2calc's inventory | `tests/test_regional.py` | 1e-9 of the gross impact |
| Factors by location in Monte Carlo against a bw2calc loop with the same seed | `tests/test_regional.py` | 1e-8 |
| Methods without factors by location: switch on and off | `tests/test_regional.py` | identical |
| Factors by spatial unit: areas, points, country means, processes with coordinates, background against an independent calculation | `tests/test_spatial.py` | 1e-12 (areas), 1e-9 |
| GLAM toxicity: methods, factors by freshwater type, processes by type | `tests/test_glam.py` | exact (1e-12) |
| Tables by spatial unit (PM of Oberschelp et al., AWARE, land use of Scherer et al., by watershed): normal factor, unit, country, region | `tests/test_units.py` | 1e-9 (1e-7 where the float32 normal factor counts) |

**Why BAFU 2026 has two tolerances.** bw2calc solves once (scipy's SuperLU with the pinned packages) and without iterative
refinement. The BAFU 2026 technosphere matrix is ill-conditioned, so a single solve is accurate to about
1e-8, depending on the platform's solver: the CI run on Linux (x86-64) of the previous development state failed with a
relative gap of 1.2e-8 against a tolerance of 1e-8, while the same test passed on macOS (arm64). The test
therefore compares LCA Wrench with bw2calc's own solution refined until its residual vanishes (1e-9), and with the
plain single solve only within what one solve can deliver (1e-6).

## Against published values

Checked on 2026-12-08 with the 0.2.0 candidate (31d695d): the factors LCA Wrench writes and uses, and the results
for a set of construction products, against the publications they come from. Factors are compared with what the
publication prints; results with the KBOB list, which BAFU's own data stand behind. On 2026-12-10, results against
five published studies (electricity, PV, cars, crops, batteries) were added; they found data errors in five of BAFU's
crop datasets.

### Factors, normalization and weighting

| What | Source | Result |
|---|---|---|
| EF 3.1 normalization and weighting, 16 categories (`data/nw/ef31.json`) | JRC file `Normalisation_Weighting_Factors_EF_3.1.xlsx`; [Andreasi Bassi et al. 2023](https://doi.org/10.2760/798894), Table 10; weights from [Sala et al. 2018](https://doi.org/10.2760/945290), Table 31 | Normalization within 2.1e-6 (rounding of the stored values), weights identical, sum 100 |
| ReCiPe 2016 endpoint normalization, I, H and E (`data/nw/recipe2016-endpoint.json`) | RIVM `Normalization scores ReCiPe2016v1.1_20190514.xlsx`, per person 2010 | Same as the sum of RIVM's categories in every digit RIVM gives. The resources total (H: 28,033 USD2013) is 27,742 USD2013 mineral resource scarcity, as published. The weighting sets are not in RIVM's report and were not checked |
| IPCC 2021 GWP100 (ecoinvent's file, as written) | [IPCC AR6 WG1, ch. 7](https://www.ipcc.ch/report/ar6/wg1/downloads/report/IPCC_AR6_WGI_Chapter07.pdf), Table 7.15, and [its supplement](https://www.ipcc.ch/report/ar6/wg1/downloads/report/IPCC_AR6_WGI_Chapter07_SM.pdf), Table 7.SM.7 | CH4 fossil 29.8, non-fossil 27.0, N2O 273, HFC-134a 1530, CF4 7380, NF3 17,400: identical. SF6 25,200 against 24,300 in Table 7.SM.7. The 25,200 is the AR6 final government draft (lifetime 3200 years instead of 1000), which the JRC's EF 3.1 and ecoinvent up to 3.11 took from the authors' GitHub; ecoinvent 3.12 uses 24,300 (its LCIA implementation report, Table 9). The IPCC errata of October 2025 lower every AR6 GWP by about 3.6 % (CH4 fossil 28.1, N2O 267, SF6 23,500); they are neither in the published report nor in ecoinvent 3.13 |
| ReCiPe 2016 midpoint climate change, I, H and E | [RIVM report 2016-0104a](https://www.rivm.nl/sites/default/files/2018-11/Report%20ReCiPe_Update_20171002_0.pdf), Table 2.2 | Identical (H: methane fossil 36, non-fossil 34, N2O 298) |
| EPS 2020d | [Steen & Rydberg 2020](https://www.lifecyclecenter.se/wp-content/uploads/2020_06_EPS-weighting-factors-version-2020d-2.pdf), Tables 3, 4 and 6 | CO2 0.288, CH4 8.21, N2O 76.7, NOx −26.4, SOx −8.45, PM2.5 232 €/kg; crude oil 0.727, hard coal 0.258, copper 131, iron 1 €/kg: identical |
| Ecological Scarcity 2021, ecoinvent's file and BAFU's template | [FOEN 2021, UW-2121](https://www.bafu.admin.ch/bafu/en/home/topics/economy-consumption/economy-and-consumption-publications/publications-economy-and-consumption/eco-factors-switzerland.html) | CO2 1, CH4 fossil 30 and biogenic 28, N2O 270, SF6 24,000, HFC-134a 1300, NOx 33, NH3 44, NMVOC 12, PM2.5 and PM10 160 UBP/g; water in Switzerland 22 UBP/m3: identical. Two values differ from the report in both implementations: SO2 12 UBP/g (report Tab. 23: 8.3) and CO2 into the lower stratosphere and upper troposphere 3.1 UBP/g (report Tab. 11 and KBOB: a factor of 2.5 on aviation CO2). The 3.1 is the 2.5 of a whole flight put on the 70 % of its CO2 emitted at cruising altitude, (2.5 − 0.3) / 0.7 = 3.14 (Frischknecht & Krebs 2021, Life Cycle Inventories of Air Transport Services, Tab. 2.1), so it gives 2.5 only where a dataset books about 70 % of its CO2 there. For the 12 no source was found: every other acid in the file follows 8.3 × its acidification potential (HCl 7.3, HF 13), ecoinvent took the factors from the developers' spreadsheet, and the same 12 in BAFU 2026's own package is an open question at sentier-bafu (issue 43) |

### Results against the KBOB list

[KBOB 2009/1:2022](https://www.kbob.admin.ch/dam/de/sd-web/6F5wTHBrmsGh/Oekobilanzdaten_%20Baubereich_Donne_ecobilans_construction_2009-1-2022_v8.02.xlsx)
(v8.02; the values are the same in v9.0) rests on UVEK LCI data DQRv2:2022, UBP'21 and IPCC 2013 GWP100. Compared:
the production column for materials (KBOB's total includes disposal), the total for energy and transport. BAFU 2025
with BAFU's own Ecological Scarcity 2021 and LCA Wrench's completed factors, its "Global warming" category / 1000 as
the climate indicator (IPCC 2013, as KBOB); BAFU 2026 with ecoinvent's Ecological Scarcity 2021 and IPCC 2021 written
from the common methods. KBOB does not name its datasets; the closest BAFU datasets are used.

| KBOB | Product, per | BAFU dataset | UBP KBOB | BAFU 2025 | BAFU 2026 | kg CO2-eq KBOB | BAFU 2025 | BAFU 2026 |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 01.002 | Hochbaubeton, kg (2300 kg/m3) | Concrete for building construction, unspecific, at plant, with resource correction | 118 | 118 | 128 | 0.0887 | 0.0890 | 0.0840 |
| 06.003 | Armierungsstahl, kg | Reinforcing steel, at regional storage, with resource correction | 1570 | 1400 | 1382 | 0.773 | 0.706 | 0.699 |
| 03.006 | Flachglas unbeschichtet, kg | Flat glass, uncoated, at plant (RER) | 1720 | 1423 | 1530 | 1.12 | 0.998 | 0.996 |
| 03.005 | Flachglas beschichtet, kg | Flat glass, coated, at plant (RER) | 1920 | 1591 | 1720 | 1.18 | 1.084 | 1.082 |
| 07.009 | Massivholz, luftgetrocknet, rau, kg | Solid wood, spruce / fir / larch Switzerland, air-dried, rough, with resource correction | 254 | 174 | **5978** | 0.0904 | 0.0620 | 0.0607 |
| 07.011 | Massivholz, kammergetrocknet, gehobelt, kg | Solid wood, spruce / fir / larch Switzerland, kiln-dried, planed, with resource correction | 413 | 311 | **7487** | 0.134 | 0.0844 | 0.0827 |
| 45.020 | CH-Verbrauchermix, kWh | Electricity, low voltage, at grid (CH) | 515 | 464 | 497 | 0.125 | 0.0971 | 0.0970 |
| 43.001 | Heizkessel Heizöl EL, kWh useful heat | Heat, light fuel oil, at boiler 10kW condensing, non-modulating | 437 | 436 | 440 | 0.343 | 0.348 | 0.347 |
| 43.002 | Heizkessel Erdgas, kWh useful heat | Heat, natural gas, at boiler condensing modulating 15kW | 279 | 282 | 317 | 0.234 | 0.252 | 0.252 |
| 62.016 | Lastwagen, Durchschnitt, tkm | Transport, freight, lorry, fleet average (CH) | 263 | 283 | 280 | 0.142 | 0.173 | 0.172 |
| 62.010 | Lastwagen 32–40 t, tkm | Transport, freight, lorry, 32t-40t gross weight, fleet average (CH) | 212 | 264 | 263 | 0.117 | 0.164 | 0.163 |

- **BAFU 2025 with BAFU's own method** is within 1 % of KBOB for concrete and both boilers. The other products are
  0.68 to 1.25 of KBOB in UBP and 0.63 to 1.40 in CO2-eq: BAFU 2025 is a later data state than DQRv2:2022, and the
  datasets are the closest, not necessarily KBOB's. Without the completed factors ([completed-factors.md](completed-factors.md))
  the same calculation gives 0.015 kg CO2-eq per kWh of heat from natural gas instead of 0.252: BAFU's template
  characterizes CO2 only without sub-compartment, and 98 % of the boiler's CO2 goes to "high. pop." and "low. pop.".
- **BAFU 2026 with ecoinvent's Ecological Scarcity 2021** agrees for concrete, steel, glass, electricity, heating and
  lorries (0.88 to 1.24 in UBP) but not for wood:
  - **Wood, 18 to 23 times KBOB.** ecoinvent's file gives "Occupation, forest, intensive" 1340 UBP/m2a, a value for
    forests in general. The FOEN report gives Swiss managed forest no impact (section 13.3.4: PDF 0), and BAFU's
    template has 0. On BAFU 2026 every product with Swiss wood in its supply chain is affected.
- **Electricity** was 0.52 of KBOB before the fix below (the final repositories for radioactive waste, 74 % of BAFU's
  UBP for the Swiss mix, had no factor) and is 0.97 now.
- **Non-renewable primary energy** (CED, non-renewable, / 3.6) is 0.76 to 1.43 of KBOB on BAFU 2026 and, with the
  names fixed below, 0.79 to 1.43 on BAFU 2025 (before: 0.05 to 1.21); heating oil 1.01 and heat from natural gas 1.18
  on both.

### Defects the check found, and their fix

The common methods are written onto BAFU 2025's flows by name (lcia_methods.py). The check found four gaps there and
one on BAFU 2026; all are fixed, with tests in `tests/test_lcia_methods.py`. Methods written before keep their old
factors until they are written again (Start → Impact methods → "Common methods …").

- **Water emitted to air counted 1000 times** (BAFU 2025). BAFU records it in kg, ecoinvent's file has its factor per
  m3, and the factor was written unchanged (96 methods: the water categories of EF, ReCiPe, Ecological Scarcity …).
  Now the units are compared, ecoinvent's taken from its elementary flows 3.9 as bw2io ships them: water in kg gets a
  thousandth of the factor per m3. Swiss electricity mix: ReCiPe's water consumption 0.365 → 0.000366 m3/kWh, EF's
  water use 15.7 → 0.0157 m3 world eq.; in an EF single score water had outweighed everything else.
- **Radionuclides in Bq counted 1000 times** (BAFU 2025). BAFU has 159 radionuclides both in kBq and in Bq; those in
  Bq (3171 exchanges, mostly isotopes of radium, lead, uranium, polonium and potassium) took the factor per kBq. Now a
  thousandth of it; for the Swiss electricity mix, heat from natural gas and concrete, EF's and ReCiPe's ionising
  radiation do not change in the first four digits.
- **Natural gas and hard coal had no factor** (BAFU 2025). BAFU writes "Gas, natural/m3", "Gas, mine, off-gas,
  process, coal mining/m3" and "Coal, hard", ecoinvent 3 "Gas, natural", "… coal mining" and "Coal, hard,
  unspecified"; so CED and CExD, the fossil resources of EF, ReCiPe, CML, EDIP and IMPACT 2002+, and EPS missed them
  (CED of heat from natural gas 0.056 MJ per MJ). Names are now also read without a unit ("/m3", "/kg") or a region
  ("…, RER", "…, GLO") at the end, and five short names in ecoinvent 3's words (`flowmap.EI2_NAMES`: "Coal, hard",
  "Sand", "Clay", "Water, well", and "Carbon dioxide" in air, which BAFU's own Ecological Scarcity 2021 counts as
  fossil). Natural gas in Nm3 takes ecoinvent's factor per Sm3 one to one, as ecoinvent's own table of version 2 to 3
  flows does (strictly, 1 Nm3 is 1.055 Sm3). CED of heat from natural gas is now 1.25 MJ per MJ. A name found in a
  unit that does not go with the factor's (standing wood in kg against m3) gets no factor and is listed with the
  method. The plain "Carbon monoxide" (10 exchanges) stays without: BAFU's own method has no factor for it either.
- **Radioactive waste in final repositories had no factor** (BAFU 2026). The EF 3.1 list has "Volume Occupied, Final
  Repository For (Low-active) Radioactive Waste" under "land use", ecoinvent's file under "natural resource, in
  ground", and the mapping pairs neither; Ecological Scarcity 2021 (47e9 and 6.8e5 UBP/m3) and EDIP 2003 missed them.
  The two are now paired (`lcia_methods.SAME_PLACE`): Swiss electricity mix 270 → 497 UBP/kWh, the residual mix 336 →
  829 UBP/kWh.

What remains: ecoinvent's Ecological Scarcity 2021 gives "Occupation, forest, intensive" 1340 UBP/m2a, where FOEN gives
Swiss managed forest none (wood above), and BAFU 2026's residual flows, which no method characterizes, stay without
factors on purpose (see [flow-mapping.md](flow-mapping.md#common-methods-written-into-a-project)).

### Results against five published studies

Calculated on 2026-12-10 (31d695d with the fixes above), on BAFU 2025 with IPCC 2013 GWP100 written from the common
methods, as for the KBOB list. Each study's product is matched with the BAFU dataset named in the tables, so the
numbers can be recalculated in the app. BAFU 2026 gives the same within 1 %, except hydropower (run-of-river +10 %,
reservoir +19 %). Ratio = BAFU / published.

**1. Electricity by technology.** IPCC AR5 WGIII, Annex III (Schlömer et al. 2014),
[Table A.III.2](https://www.ipcc.ch/site/assets/uploads/2018/02/ipcc_wg3_ar5_annex-iii.pdf) (p. 1335): life-cycle
ranges compiled from harmonised literature reviews, g CO2-eq/kWh.

| Technology | Published median (min–max) | BAFU 2025 dataset | BAFU 2025 | Ratio to median |
|---|---:|---|---:|---:|
| Coal, pulverised | 820 (740–910) | Electricity, hard coal, at power plant (DE) | 1025 | 1.25 |
| Gas, combined cycle | 490 (410–650) | Electricity, natural gas, at combined cycle plant, best technology (RER) | 467 | 0.95 |
| Nuclear | 12 (3.7–110) | Electricity, nuclear, at power plant pressure water reactor (CH) | 13.8 | 1.15 |
| Hydropower | 24 (1–2200) | Electricity, hydropower, at reservoir power plant (CH); … at run-of-river power plant (CH) | 7.5; 3.4 | 0.31; 0.14 |
| Wind onshore | 11 (7–56) | Electricity, at wind farm (RER); Electricity, at 100MW wind farm, onshore, 4.5 MW turbines (RER) | 14.5; 10.1 | 1.32; 0.92 |
| PV, rooftop | 41 (26–60) | Electricity, PV, at 3kWp slanted-roof, single-Si, panel, mounted (CH) | 33.5 | 0.82 |
| PV, utility | 48 (18–180) | Electricity, PV, at 560 kWp open ground, single-Si (CH); … at 570 kWp open ground, multi-Si (ES) | 41.7; 22.6 | 0.87; 0.47 |

All lie within the published ranges except coal. BAFU's German hard coal plants run at 39.3 % net efficiency, AR5's
harmonisation at 43.0 % (Annex II, Table A.II.13): that alone is a factor of 1.09. Alpine hydropower has none of the
reservoir methane that sets the median. The table compiles reviews with mixed GWP sets, so gaps of a few percent mean
nothing.

**2. Rooftop PV.** IEA PVPS Task 12: the
[2022 fact sheet](https://www.iea-pvps.org/wp-content/uploads/2022/11/Fact-Sheet-IEA-PVPS-T12-23-LCA-update-2022.pdf)
(p. 4) gives a Swiss residential mono-Si rooftop system 43 g CO2-eq/kWh for 2020 and for 2021, at 976 kWh/kWp; the
[2023 update](https://iea-pvps.org/wp-content/uploads/2024/05/Slides_IEA-PVPS-T12_Fact-Sheet-update-2023_v2.0.pdf)
(slide 11) gives 36 g. BAFU 2025's 3 kWp mono-Si system has the same yield, 30 years and 0.7 % degradation a year,
and gives 33.5 g (multi-Si 33.7): 0.78 of the 2020 and 2021 value, 0.93 of 2023. Its panels are larger (15.85 m² for
3 kWp, 18.9 % efficiency; the fact sheet 19.5 to 20 %), so the gap lies upstream, in module production (BAFU: the
2018 market, 72 % from China). It was not resolved; both rest on UVEK data (the fact sheets on DQRv2:2020 and 2022).

**3. Passenger cars.** PSI for FOEN, Sacchi & Bauer (2023),
[Life-cycle inventories for on-road vehicles](https://doi.org/10.5281/zenodo.7788737), the source of BAFU's 2021
cars. Its spreadsheet (`vehicles_overview_and_LCIA_scores_250323.xlsx`, sheet "passenger cars", column "Simapro")
gives each dataset's GWP calculated in SimaPro on UVEK:2018, under the same names. Per vehicle-km:

| Dataset (CH) | PSI, UVEK:2018, g | BAFU 2025, g | Ratio |
|---|---:|---:|---:|
| Transport, passenger car, gasoline, Medium, 2021, EURO-6d | 242.6 | 246.9 | 1.02 |
| Transport, passenger car, diesel, Medium, 2021, EURO-6d | 213.2 | 217.4 | 1.02 |
| Transport, passenger car, battery electric, NMC-622 battery, Medium, 2021 | 110.1 | 97.1 | 0.88 |
| Transport, passenger car, battery electric, LFP battery, Medium, 2021 | 109.1 | 95.8 | 0.88 |
| Transport, passenger car, battery electric, NMC-622 battery, label-certified electricity, Medium, 2021 | 86.0 | 79.9 | 0.93 |

The spreadsheet lists a lifetime of 162,000 km; BAFU's datasets carry 200,000 km (5e-6 cars per km), as the report's
text says. At 162,000 km the electric car's vehicle share (55.0 g) grows by 12.9 g, to 110.0 g, PSI's value; the
gasoline car would grow by 9.0 g, to 256 g (1.05). The same inventories on ecoinvent 3.7.1 give 11 to 34 % more
(electric car, NMC-622: 157.8 g), and [Sacchi et al. 2022](https://doi.org/10.1016/j.rser.2022.112475) (ecoinvent 3.8
with premise) about 145 g for the electric and 270 g for the petrol car (read from SI Fig. 18). The background data
explain those gaps, not the calculation.

**4. Crops.** Agroscope's Swiss crops,
[Nemecek et al. 2005](https://ira.agroscope.ch/de-CH/Page/Einzelpublikation/Download?einzelpublikationId=19329) (FAL
Schriftenreihe 58, Anhang 7b: valley region, IPCC 2001 GWP100, per kg dry matter at the farm gate), and the global
meta-analysis of [Poore & Nemecek 2018](https://doi.org/10.1126/science.aaq0216) (Data S2, sheet "Results - Retail
Weight", per kg at retail; the share of farm and land-use change as Our World in Data splits it). BAFU's wheat grain
has 15 % moisture, its potatoes 78 %.

| Product | BAFU 2025 dataset (CH) | BAFU 2025, kg CO2-eq/kg | Per kg dry matter | Agroscope 2005 | Ratio |
|---|---|---:|---:|---:|---:|
| Wheat grain, integrated | Wheat grains IP, at farm | 0.510 | 0.600 | 0.692 | 0.87 |
| Wheat grain, organic | Wheat grains organic, at farm | 0.465 | 0.547 | 0.913 | 0.60 |
| Potatoes, integrated | Potatoes IP, at farm | 0.104 | 0.471 | 0.653 | 0.72 |

| Product | BAFU 2025 at the farm, kg CO2-eq/kg | Poore & Nemecek, farm and land-use change, mean | Poore & Nemecek at retail, median (10th–90th percentile) |
|---|---|---:|---:|
| Potatoes | 0.104 (Potatoes IP, at farm, CH) | 0.19 | 0.47 (0.16–0.63) |
| Tomatoes | 0.31 (hors-sol greenhouse, ES); 0.54 (organic, tunnel, CH); 12.6 (hors-sol heated greenhouse, CH: data error below) | 1.08 | 0.65 (0.39–5.95) |
| Strawberries (theirs: berries and grapes) | 2.62 (heated greenhouse, CH); 55.5 (tunnel, CH) and 383 (tunnel, ES): data error below | 0.74 | 1.39 (0.77–2.67) |

BAFU's crops sit at the low end of the global spread: Swiss farming without land-use change, at the farm gate. Against
Agroscope's 2005 values they are 13 to 40 % lower; BAFU 2025's crop inventories are a later state, and the organic
wheat gap was not resolved. Poore & Nemecek's wheat refers to bread and is not compared. The potato columns of
Anhang 7b were read from the PDF's text.

**5. Li-ion batteries.** [Dai et al. 2019](https://doi.org/10.3390/batteries5020048) (Argonne GREET, IPCC 2013
GWP100), the source of carculator's NMC data: an NMC111 pack of 23.5 kWh has 72.87 kg CO2-eq/kWh (SI Table S2) at
143 Wh/kg, so 10.4 kg CO2-eq per kg; its cells (197 Wh/kg) about 11.0 kg per kg, worked out from SI Tables S1 and S2
(the paper does not print it). BAFU 2025's "Battery cell, NMC-111" (GLO) gives 10.1 kg per kg (0.92; 51 kg per kWh at
197 Wh/kg), its whole battery "Battery, Li-ion, NMC111, rechargeable, prismatic" (GLO) 11.5 kg per kg (1.10 of the
pack). BAFU's cells use 4 kWh of Chinese electricity and 14.4 MJ of heat per kg (Schmidt et al. 2019), Dai's the 2017
US grid. NMC-622, NCA and LFP cells: 10.1, 10.4 and 8.3 kg per kg.

### Data errors the studies revealed

Two groups of datasets in BAFU 2025 and BAFU 2026 give results far outside every published range. LCA Wrench
calculates them as written; they need correcting at the source.

- **Strawberries from unheated plastic tunnels** (conventional CH and ES, organic CH). Per kg of strawberries, 18.1 kg
  (CH) and 126.2 kg (ES) of polyethylene go to municipal incineration, while the datasets use 0.036 to 0.042 kg (CH)
  and 0.0096 kg (ES) of polyethylene directly. Divided by the yield (1 / the plastic tunnel's area per kg: 14,000,
  12,000 and 55,000 kg/ha), each amount equals the dataset's HDPE input to within 0.3 %: most likely an amount per
  hectare. That incineration gives 54.8 and 382.6 kg CO2-eq, 99 % of the result; without it, 0.68 and 0.71 (CH) and
  0.64 kg (ES), just below Poore & Nemecek's 10th percentile for berries and grapes (0.77). The water released is off
  in the same way: 493 m3 against 0.035 m3 of tap water (CH; that tap water times 14,000 kg/ha), 7718 m3 against
  0.117 m3 taken (ES; see [regional-factors.md](regional-factors.md)). It turns water-use results strongly negative:
  ecological scarcity totals of -9,186 and -13.9 million UBP per kg, EF 3.1 water use (BAFU 2026) of -21,173 and
  -331,500 m3 world-eq per kg.
- **Tomatoes from heated greenhouses, CH** (early and late harvest). 2.72 kg of low-alloyed steel (rolled into
  sections) and 1.67 kg of injection-moulded polypropylene per kg of tomatoes, besides 0.032 m2 of greenhouse, give
  11.9 of the 12.6 kg CO2-eq. At 31 kg of tomatoes per m2 (1 / 0.032), that is 84 kg of steel per m2 every year.
  Without them, 0.68 kg CO2-eq, which is low for a heated greenhouse (6.7 MJ of natural gas heat per kg).

### Not checked

REX ([Cabernard & Pfister 2021](https://doi.org/10.1016/j.scitotenv.2020.142587)) publishes shares (e.g. half of the
EU's water stress footprint caused outside the EU) and per-capita values without units, no totals. A check needs the
2015 RMRIO file (about 4.9 GB) and was not done.

## Activity Browser

The Activity Browser calculates with bw2calc, so its totals and contribution tables rest on the same calculation as
the bw2calc column above. A comparison with the Activity Browser's own contribution and Sankey code (Activity
Browser 3.0) was done once by hand during development in November 2026; it is not part of this repository and no
figures from it are given. The Sankey diagrams differ by definition: see [../COMPARISON.md](../COMPARISON.md).

## Real ecoinvent data

LCA Wrench has been tested with real ecoinvent data by one of the authors. ecoinvent data cannot be redistributed, so
the automated tests and this script use the free BAFU data, and the ecoinvent import is tested with a miniature
ecoinvent-shaped test database.

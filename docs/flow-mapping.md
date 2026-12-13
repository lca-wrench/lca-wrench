# Methods across lists of elementary flows (flow mapping)

A project can hold data on two lists of elementary flows: ecoinvent's (`biosphere3`, also EXIOBASE imported onto it) and
the EF 3.1 reference list (BAFU 2026 through sentier-brightway, `ef-3.1-biosphere`). Each method is implemented on one
list: the methods ecoinvent ships on `biosphere3`, sentier's EF 3.1 on `ef-3.1-biosphere`. On a product of the other
list such a method finds no factor and gives 0, which looks like a result. In a project with ecoinvent 3.12 (with its
LCIA methods), BAFU 2026 and EXIOBASE there were 548 methods on `biosphere3` only, 85 also on EXIOBASE's flows and 25
on `ef-3.1-biosphere` only, so no method covered a BAFU and an ecoinvent product at once.

## What LCA Wrench does

- **Compare** shows for each product whether the method has factors for its flows (`lca_wrench/flowmap.py`,
  `coverage`): its own, partly through the flow mapping (marked ≈), or none (then "–" and the list it lacks, not 0). In
  Compare, only the methods with factors for all products compared are offered (the open one stays, marked ⚠). Lists
  no method has factors on (BAFU 2026's residual flows) do not count.
- **Flow mapping:** `ecoinvent-3.11-biosphere-EF-3.1-biosphere` (randonneur_data; GLAD mappings plus manual and
  algorithmic matches; CC BY 4.0; see `lca_wrench/data/flowmaps/README.md`) matches 9238 ecoinvent flows to EF 3.1 flows
  by UUID; 9228 have the same unit and are used. A method that covers one list gets factors for the matched flows of the
  other: an EF flow takes the mean factor of the ecoinvent flows matched to it, an ecoinvent flow the factor of its EF
  flow. Only flows of a list the method has no factor on at all are filled, so its own factors (and zeros) stay. The
  mapping is applied in the calculation (engine, cross-check with bw2calc, Monte Carlo and sensitivity) and never
  written into the project. It is on by default; the switch is in Compare and applies to all calculations. At their
  import, EXIOBASE's emissions and REX's blue water and land reach the EF 3.1 list through the same mapping
  ([data.md](data.md)).

## A list with ecoinvent's names but codes of its own (BAFU 2025)

BAFU 2025's elementary flows carry ecoinvent's names ("Benzene", "Occupation, annual crop, non-irrigated,
intensive") under codes of their own and with ecoinvent 2's compartments ("emissions to air / high. pop."), so the
mapping's UUIDs do not reach them. `flowmap.named` finds the mapping's ecoinvent flow of the same name, unit and
compartment, with the compartments in ecoinvent 3's words ("high. pop." is "urban air close to ground", "low. pop."
"non-urban air or from high stacks", a river or lake "surface water", groundwater "ground-"), a name also without a
country or region at the end ("…, CH", "…, RER", "…, GLO") or a unit ("Gas, natural/m3"), five short names in ecoinvent
3's words ("Coal, hard" is "Coal, hard, unspecified"; also "Sand", "Clay", "Water, well" and "Carbon dioxide" in air,
which BAFU's own Ecological Scarcity 2021 counts as fossil), a land use flow in ecoinvent's land, a resource without
sub-compartment in the one its name has if only one; and through it the EF 3.1 flow. In BAFU 2025 that reaches 1559
of 2678 flows. The methods
written from GLAM's workbooks and Scherer et al.'s land use tables use it ([regional-factors.md](regional-factors.md));
the calculation does not fill methods through it.

## Only where it holds

EF 3.1 is implemented on both lists in such a project, so each direction was checked against the native implementation
on electricity, cement, steel, transport, heat, tap water, wheat and polyethylene. The table gives the ratio mapped /
native for ecoinvent's methods on 7 BAFU products. The other direction, EF methods on ecoinvent's flows, was checked the
same way on 8 ecoinvent products. Those ratios are results on ecoinvent data and are not published; "Filled" takes both
directions into account:

| Kind of impact | ecoinvent methods on EF flows (BAFU) | Filled |
|---|---|---|
| Climate change (also fossil, biogenic, land use) | 1.00 | yes |
| Acidification, eutrophication (freshwater, terrestrial), photochemical ozone, land use | 1.00 | yes |
| Eutrophication marine | 0.97–1.00 | yes |
| Ionising radiation | 0.96–0.99 | yes |
| Ozone depletion | 0.32–0.93 | only EF → ecoinvent |
| Mineral resources | 1.00 | only ecoinvent → EF |
| Particulate matter | 0.77–0.98 | no |
| Toxicity | 0.08–0.98 | no |
| Water use | 0.00–0.28 | no |
| Energy resources (kg against MJ) | 0 | no |

The kind of impact is the topic of the category (`overview.topic`), so the rule applies to every method family (ReCiPe,
IPCC, Ecological Scarcity and so on); single scores and endpoints that add up several kinds are never filled. On real
data (the project above): a BAFU 2026 product is covered by 318 instead of 25 methods (293 through the mapping), a BAFU
and an ecoinvent product together by 305 instead of none. Ecoinvent's IPCC 2021 on BAFU's Portuguese low-voltage
electricity gives 0.20238 kg CO₂-eq, sentier's EF 3.1 natively 0.20251.

## Common methods written into a project

A project gets ecoinvent's methods (ReCiPe 2016, Ecological Scarcity 2021, EPS 2020d, IMPACT 2002+, CML, USEtox …) only
with an ecoinvent import; BAFU 2026 brings sentier's EF 3.1 and nothing else. Start → Impact methods → "Common methods
(ReCiPe, UBP, EPS …) …" writes them into the open project from the file bw2io ships, `bw2io/data/lcia/lcia_39_ecoinvent.zip`
(ecoinvent's LCIA implementation 3.9: 762 methods in 44 families on ecoinvent's flow UUIDs; `lca_wrench/lcia_methods.py`).
Families with a single score come first; the variants without long-term emissions ("no LT") are hidden unless asked for.
A family the project already has from another source (ecoinvent's import, BAFU 2025's Ecological Scarcity 2021) is not
offered, as two implementations in one family would mix in its single score. Written again, a family is replaced;
removed, its methods also leave the calculation setups that used them.

Unlike the mapping in the calculation, which fills a method only where that holds, the methods are written onto each
flow list with rules of their own:

- **ecoinvent's list**: by UUID, as ecoinvent's import does.
- **EF 3.1 list** (BAFU 2026): through the mapping above. An EF flow matched by several ecoinvent flows gets their mean.
  Fossil fuels are in kg or m³ in ecoinvent and in MJ in EF 3.1, so the factor per MJ is the one per kg (m³) divided by
  the fuel's net calorific value from the same file (hard coal 18.01 MJ/kg, natural gas 36 MJ/m³, crude oil 43.4 MJ/kg).
  A metal ore goes to the EF flow the mapping gives the other ores of the same metal. EF flows in compartments the
  mapping leaves out (the lower stratosphere, where ozone depletion happens) take the factor of the same substance in
  the matching ecoinvent compartment, and EF's PM10 that of ecoinvent's coarse fraction, as ecoinvent's own EF 3.1 does.
  The volume of a final repository for radioactive waste, under "land use" in EF and a resource in ecoinvent (same
  names, m³), takes ecoinvent's factor (Ecological Scarcity 2021, EDIP 2003).
- **ecoinvent's names under codes of their own** (BAFU 2025): by name and compartment, as above, on lists the project's
  other methods characterize. The units must go together; ecoinvent's are those of its elementary flows 3.9 (the
  file's version, shipped with bw2io). Water in kg against a factor per m³ takes a thousandth of it, as does activity
  in Bq against a factor per kBq; natural gas in Nm³ counts as ecoinvent's Sm³ one to one, as ecoinvent's own table of
  version 2 to 3 flows does. A flow in a unit that does not go with the factor's (standing wood in kg against m³) gets
  no factor; the method lists it with its coverage. BAFU 2026's residual flows, which no method has a factor for, stay without: otherwise
  every other method would count them as a list it lacks (Compare and the single scores would say "missing").

**Checked with BAFU 2026.** ecoinvent's EF v3.1, written this way, against sentier's native EF 3.1 (60 random BAFU 2026
products, median ratio written / native): climate change, acidification, the three eutrophications, ionising radiation,
land use, ozone depletion, particulate matter, photochemical ozone, fossil and mineral resources 1.00 (within 0.2 %);
freshwater ecotoxicity 0.97, human toxicity non-cancer 0.97 and cancer 0.90, all from factors without a flow (no factor
differs); water use 0.13. Of the factors of a family 97–99 % find a flow of BAFU 2026 (Ecological Scarcity 2021 97 %, EPS
2020d 98 %, ReCiPe 2016 endpoint (H) 98 %, EF v3.1 99 %); the dialog shows the share per family after writing. Checked
against published values and the KBOB list of Swiss construction data: [validation.md](validation.md#against-published-values).

**Water.** ecoinvent's implementation counts consumed water as water emitted to air (evaporation), as ecoinvent's data
record it. BAFU 2026 records withdrawals and releases and only part of the evaporation, so on its flows the water
methods get only part of the consumption. Such methods carry a caution mark ("use with care") in the method choice,
also a family total that includes water (Ecological Scarcity 2021's total UBP).

Single scores of BAFU 2026's "Electricity, low voltage, residual mix CH" (1 kWh) with the methods written: EF 3.1
(sentier) 0.0399 mPt, ReCiPe 2016 endpoint (H) 0.0042 Pt, Ecological Scarcity 2021 829 UBP (most of it the final
repositories for radioactive waste of its nuclear share), EPS 2020d 0.22 EUR 2018.

API: `GET /api/lcia-methods` (the families and their state in the project), `POST /api/lcia-methods/write` and
`POST /api/lcia-methods/remove` with `{"families": [...]}`.

## Tests

`tests/test_backgrounds.py` uses two small flow lists carrying real UUIDs of the mapping: both directions, water not
filled, Compare's coverage and method list, the switch, the cross-check and Monte Carlo. `tests/test_glam.py` and
`tests/test_units.py` check BAFU 2025's flows by name (benzene to a river reaches EF's benzene to fresh water), by CAS
number (xylene; not with two EF flows of one CAS number) and its land use flows by name. `tests/test_lcia_methods.py`
writes ecoinvent's methods onto an ecoinvent list, an EF 3.1 list and a BAFU 2025 list (fuels per MJ, stratosphere,
PM10, ores, water with its caution, the residual list left out), the single scores, removal and the API.

A related mechanism, which completes factors within one list for sub-compartments, is described in
[completed-factors.md](completed-factors.md).

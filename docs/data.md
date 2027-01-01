# Data and imports

Nothing is bundled except the flow mapping (see [flow-mapping.md](flow-mapping.md)), the sector matching for EXIOBASE
(`lca_wrench/data/sectors`, see [features.md](features.md#other-database-the-same-product-with-another-background-database)),
GDP by country from the World Bank (`lca_wrench/data/regions`, CC BY 4.0, for the weights of factors by location, see
[regional-factors.md](regional-factors.md)), the normalization and weighting factors of the single scores
(`lca_wrench/data/nw`, EF 3.1 and ReCiPe 2016 endpoint) and REX's labels of countries and industries
(`lca_wrench/data/rex`, CC BY 4.0). The data for regionalized assessment (the universal regionalization layer, PM of
Oberschelp et al. 2020, land use of Scherer et al. 2023, GLAM's workbooks, LC-IMPACT 1.3 and AWARE 2.0 per unit of the
layer, AWARE 1.2 per watershed, the JRC's EF 3.1 workbook) are downloaded on request from their repository (the
openly licensed ones: Start → Impact methods → Download open data …) or loaded from the user's own copies, and kept
on that computer only: see
[regional-data.md](regional-data.md). The place search in the map dialog asks OpenStreetMap's Nominatim, only after
the user allows it (the text typed, nothing else; © OpenStreetMap contributors, ODbL). All LCA data are downloaded or
imported by the user, under the terms of their publisher. A new project is made from the start page or the project
selection (**New project**): an empty Brightway project, or one with background data right away. An empty open project
shows "This project is still empty" with the same imports. Code: `lca_wrench/imports.py` (projects, jobs),
`lca_wrench/ecoinvent.py`.

| Content | How |
|---|---|
| Empty | `bd.projects.create_project`, Brightway 2.5 format |
| BAFU 2025 | `setup_daten.py`, template from files.brightway.dev |
| BAFU 2026 with EF 3.1 | sentier-brightway, see below |
| ecoinvent with account | bw2io `import_ecoinvent_release` as in Activity Browser 3: log in with your own ecoinvent account; "Log in and show versions" lists what the account may download; download (about 1 GB, then in the cache of ecoinvent_interface), biosphere, datasets, methods from the LCIA file of the version |
| ecoinvent from files | the same bw2io function with files downloaded from ecoinvent.org: `ecoinvent 3.x_<model>_ecoSpold02.7z` (or the unpacked folder) and, for the methods, `ecoinvent 3.x_LCIA_implementation.7z` (or the `.xlsx` from it). LCA Wrench reads version and system model from the file name |
| premise, EXIOBASE, REX, HESTIA | "Add a database", see below |

LCA Wrench has been tested with real ecoinvent data by one of the authors; ecoinvent data cannot be redistributed, so
the automated tests use the free BAFU data and a miniature ecoinvent-shaped test database (`tests/ecoinvent_mini.py`).

## BAFU 2025

`setup_daten.py` downloads `BAFU-2025-v2` from the official Brightway template (files.brightway.dev; about 62 MB) into
the project `bafu-2025`. Methods: the 21 categories of ecological scarcity 2021 from the template, plus two that
`setup_daten.py` derives:

- *Climate change, kg CO₂-eq*: the UBP factors for "Global warming" divided by 1000 UBP per kg CO₂. This is not a
  standalone IPCC method: the factors are rounded (CH₄ 30, N₂O 270, SF₆ 24,000), and fossil CO₂ emitted in
  "stratosphere + troposphere" (aviation) counts 3.1 times, as in ecological scarcity 2021. EF 3.1 in BAFU 2026 uses the
  IPCC AR6 values (CH₄ 29.8, N₂O 273, SF₆ 25,200) and counts fossil CO₂ once.
- *UBP total*: the sum of all 21 categories.

In Brightway they are stored as `("Werkbank", "Klimawandel", "kg CO2-eq, abgeleitet aus UBP 2021")` and
`("Werkbank", "Umweltbelastungspunkte gesamt", "UBP 2021")` (`CLIMATE_METHOD`, `UBP_TOTAL_METHOD` in
`lca_wrench/service.py`). "Werkbank" is an earlier name of the app, kept so that existing projects still find these
methods.

The example model (e-bike) is a simplified teaching example with estimated amounts, not a validated dataset.
Background data stays unchanged: changes happen only in your own models or in a working copy of the project
(`projects.copy_project`, about 420 MB).

## BAFU 2026 with EF 3.1

Besides BAFU 2025, LCA Wrench can set up BAFU 2026 with the 25 categories of EF 3.1 via
[sentier-brightway](https://github.com/sentier-dev/sentier-brightway) (`lca_wrench/bafu2026.py`). In the app: start page
(or project selection), "Import BAFU 2026", as long as the project `bafu-2026` does not exist yet. By hand:
`.venv/bin/python setup_daten.py --bafu-2026`.

- sentier-brightway loads the inventory, the EF 3.1 biosphere, the methods and the mapping of the BAFU flows to EF 3.1
  from fixed versions of the Sentier data repositories (about 36 MB, each file checked against its sha256, then cached)
  and writes with bw2data: `bafu-2026` (11,947 activities, background), `ef-3.1-biosphere` (biosphere flows),
  `bafu-2026-residual` (113 BAFU flows without an EF counterpart, without a factor) and the methods
  `("sentier", "EF v3.1", …)`. 95.8 % of the flows and 96.8 % of the emission exchanges are mapped to EF 3.1.
- Like the ecoinvent import, it goes into a new or empty project; a project with data is never touched. If it fails,
  LCA Wrench removes what it created and returns to the previous project.
- The start method is EF 3.1 *Climate change*. The two derived UBP methods and the environmental profile in UBP are not
  available there (no ecological scarcity in this project).
- Packages: `sentier-brightway` as a GitHub archive of a fixed commit in the requirements (no git needed), plus `pyarrow`;
  for ecoinvent `ecoinvent_interface` (with `py7zr` for the 7z files).
- Tested in `tests/test_bafu2026.py`: import into a separate test project, roles, existing installation unchanged, a
  failed import leaves nothing behind, API.

## ecoinvent

- **Same function as in the Activity Browser:** in both routes bw2io `import_ecoinvent_release` itself runs. For files it
  gets a replacement for ecoinvent_interface that supplies the local files. Linking, biosphere (`ecoinvent-3.x-biosphere`),
  database (`ecoinvent-3.x-cutoff` …) and methods (`("ecoinvent-3.x", …)`) are named as in the Activity Browser.
- **Login:** user name and password go only to ecoinvent (via ecoinvent_interface) and appear in no log. They are
  saved only with the checkbox "Save the login on this computer (like the Activity Browser)", in the same place as the
  Activity Browser. LCA Wrench uses a login already saved there if the fields are left empty.
- **New, empty, or added to the open project.** Start, "Background data for calculating", "Add a database" puts one
  more database into the open project (ecoinvent, BAFU 2026, a premise scenario, EXIOBASE, REX or HESTIA, chosen in
  the dialog). Adding never overwrites: an existing database of the same name is refused, and ecoinvent's methods are
  written only when the project does not have those of that version yet. If something goes wrong, LCA Wrench removes
  the new project entirely or, in an existing project, the databases and methods the import created.
- **Background job:** the dialog shows the steps (log in, download, read datasets, write, methods, prepare the
  calculation). The import takes a long time. While it runs, LCA Wrench holds all other requests (Brightway has one
  current project per process). Reloading the page shows the running job again. At the end the project is open and the
  matrix factorized.
- bw2io reads the datasets with several processes; LCA Wrench switches this on only if the worker processes can load
  the main program (otherwise they would restart endlessly) and there are more than 200 datasets.
- Tests (`tests/test_imports.py`) use a small release in the format of ecoinvent.org (`tests/ecoinvent_mini.py`: two
  datasets, biosphere flows from bw2io, an LCIA file): empty project; from archive and from folder, with and without
  LCIA file; path with account (login service replaced); failed imports leave nothing behind; a project with data is
  refused; API.

## Real projects (for example ecoinvent in Activity Browser 3)

- **Nothing is opened by itself.** Without a last chosen project (and without `bafu-2025`) the app starts without a
  project and asks. Everything except project selection and copying then answers with 409 "Please choose a project at the
  top first."
- **Test copy** (`service.copy_project_files`, `/api/project/copy`): copies a project of any format file by file, without
  opening the original, and opens the copy ("… (LCA Wrench)", in `lca-wrench.json` under `testcopies`). In a copy made
  by LCA Wrench (test copy or working copy) all foreground databases can be changed.
- **Conversion on opening:** a project created with an older Brightway 2.5 version gets the automatic updates of bw2data
  when it is first opened (for example "4.7 database dependencies": all databases and methods are reprocessed, which
  takes minutes for ecoinvent). `service.pending_updates` reads this from `preferences.pickle` without opening the
  project. Such projects are marked in the selection; the app asks ("Make a test copy" recommended, or "Open the
  original") and never opens them by itself, not even for Compare or Versions.
- **Projects from Activity Browser 2** (Brightway 2, without the 2.5 marker) are never opened by LCA Wrench: Brightway
  2.5 would convert them on opening, and afterwards Activity Browser 2 could no longer read them. They are marked in the
  selection; choosing one explains this and offers a copy (`service.copy_older_project`: the folder is copied file by
  file, and only the copy is converted). If the app starts in an empty project, the start page offers the copies.
  Projects in the 2.5 format (Activity Browser 3) are opened directly; Brightway may rebuild its processed data.
- **Foreign databases are protected:** a database that refers to background data but was not created in LCA Wrench is
  calculated live, but not changed or deleted in the original (`models.writable_databases`). Project parameters are
  locked as soon as such databases have parameters.
- **Undo checks first:** every step remembers the state after it. If another program has changed the data in the
  meantime, nothing is overwritten: the app reports it and clears the history. Steps already undone stay undone.
- **Changes from outside** (Activity Browser, a script) are read: LCA Wrench compares the project's files before
  every request (the page asks every 3 s) and reloads the view when they changed. A database another program writes
  in steps (the list, the rows, the list again when processed) is read completely at the next check, also when a step
  lands while LCA Wrench reads or answers a request. See [calculation.md](calculation.md#changes-from-outside).
- **A project that cannot be loaded** (for example an unknown database backend) shows the error and the project
  selection instead of staying at "Loading Brightway project …"; it is not opened again at the next start. A project
  deleted from outside is not recreated.
- **Other websites** in the browser cannot send requests (`Origin` and `Sec-Fetch-Site` are checked).

Tested in `tests/test_safety.py` and `tests/test_older_projects.py`. Limit: the Activity Browser and LCA Wrench working
on the same project at the same time can overwrite each other's entries in `databases.json` or calculation setups (the
last writer wins); close the Activity Browser first.

What the app manages itself is stored in `lca-wrench.json` in the Brightway folder (an older `werkbank.json` is still
read): working copies, which databases are your own models, the history for "Undo", and confirmed matches of "Other
database".

## Several background databases: one, or combined

A project can hold several background databases: BAFU and ecoinvent, two ecoinvent versions, premise scenarios, or
EXIOBASE. Start, **Background data for calculating** (and the "Background" list in the header, as soon as there are
two) chooses what a calculation uses (`lca_wrench/backgrounds.py`):

| Choice | What is calculated |
|---|---|
| **One database** | Everything on exactly this database. Inputs of the models from another background database are taken from their counterpart in the chosen one: the same code (premise and newer ecoinvent versions keep the codes), otherwise the same name, reference product, location and unit, otherwise the nearest location (DE → RER → GLO → RoW). An input without counterpart keeps its database, which then joins the calculation; the card says so. The same model can thus be calculated on ecoinvent today or on a scenario for 2040 without copying it |
| **Combine several** | Several databases at once, with the links as stored: for example ecoinvent for materials and EXIOBASE for services in euro (hybrid LCA), or BAFU next to ecoinvent |
| **Automatic** (default) | All process databases, without scenarios and input-output tables |

The choice is kept per project in LCA Wrench's registry, not in the project. Search shows the chosen databases (and the
models). With one database or several chosen, a dataset of another database (opened from a model, or added to Compare)
is calculated as its counterpart there ("calculated as …" in the result). In automatic mode a dataset of a database it
leaves out (a premise scenario, EXIOBASE) is calculated on its own database instead. Background data on top of another
background (HESTIA's crops on BAFU 2026) is process data: the automatic choice takes it, and whichever way it is chosen
the database below it is calculated with it. **Compare**, "With every
background", calculates the last product once per process and scenario database (today against 2030, 2050 …). Monte
Carlo and the bw2calc cross-check follow the links as stored, so they refuse to run while inputs are taken from
counterparts, and say why. How the databases are solved: [calculation.md](calculation.md).

## Future scenarios with premise

"Add a database", **Future scenario (premise)**: [premise](https://github.com/polca/premise) recalculates an ecoinvent
database of the project (3.5 to 3.12, cut-off or consequential) along a scenario of an integrated assessment model
(REMIND, REMIND-EU, IMAGE, MESSAGE, TIAM-UCL; pathways such as SSP2-NPi, SSP2-PkBudg1000, SSP2-M) for one or more
years between 2005 and 2100. Each year becomes a database of its own, for example
`ecoinvent-3.10-cutoff remind SSP2-NPi 2040`, marked as a scenario.

- **Only scenarios that exist:** premise lists every pathway for every model, but its archive of scenario files on
  Zenodo has only some pairs (premise 2.5.2 uses record 22227290, which has no "SSP2-Base" and nothing for GCAM or
  WITCH; asking for another pair fails with a 404). The dialog asks Zenodo which files the archive holds and offers for
  each model only the pathways whose file premise would find there or already on this computer. If Zenodo cannot be
  reached, it shows premise's full list with a note.
- **Own environment:** premise 2.5.2 needs numpy 1.26, pandas 2.x and scipy 1.13, older than LCA Wrench. It therefore
  gets a Python environment of its own next to the app (`.premise-venv`, set up once from the dialog with uv from
  `lca_wrench/premise-requirements.txt`, about 1 GB) with the same versions of Brightway (bw2data 4.8) and deepdiff
  (8.6.2) as the app, so both read and write the project alike. When a new version of LCA Wrench asks for other
  versions there, the next scenario job updates the environment first (one set up by 0.1.0 has bw2data 4.7). It runs
  as a separate process (`lca_wrench/premise_worker.py`); the app stays usable.
- **Key:** premise's scenario data are encrypted; the premise authors give out the key for free. It goes to the worker
  on stdin (not visible in the process list) and is stored only with "Save the key on this computer"
  (`premise-key.txt` next to `lca-wrench.json`). The scenario data may not be passed on.
- **Run:** a run takes a long time and several GB of memory. A failed run removes the databases it made.
- **The database list is protected:** bw2data keeps the list of a project's databases in `databases.json`. If a value in
  it cannot be written as JSON, bw2data's atomic write still swaps in the new file, which is then empty, and no program
  can open the project. The worker therefore gives premise copies of the scenario descriptions, checks the list before
  every write, and puts back the list from before the run should it be unreadable.
- **Tests:** the job, the worker, the cleanup and the use of the result are tested with a stand-in for premise with
  the same interface (`tests/fake_premise`, which also adds a path to the scenario descriptions and can fail after
  writing), in `tests/test_backgrounds.py` and in the browser. A real premise 2.5.2 run with ecoinvent 3.12 (IMAGE
  SSP2-M) wrote its databases (documented with 0.1.0, whose environment pinned bw2data 4.7); one with the pins of
  0.2.0 is still open. Neither is part of the automated tests.

## EXIOBASE (multi-regional input-output)

"Add a database", **EXIOBASE**: downloaded from Zenodo (versions 3.8 to 3.8.2, a year, product × product or
industry × industry, 0.6 to 1 GB) or from a file or folder already downloaded (`lca_wrench/exiobase.py`, bw2io's
importer, as a separate process). About 200 products in 49 regions in million euro, with emissions and resources.

- Emissions are linked to a biosphere database of the project chosen in the dialog. bw2io's table gives each EXIOBASE
  flow an ecoinvent name and compartment, found directly in ecoinvent's list. EF 3.1's reference list (BAFU 2026,
  `ef-3.1-biosphere`) has other names ("Carbon Dioxide (fossil)"), so there the ecoinvent name, compartment and unit go
  through the flow mapping ecoinvent ↔ EF 3.1 ([flow-mapping.md](flow-mapping.md)) to an EF flow, found by its UUID: 444 of
  EXIOBASE's 1,113 flows, among them CO₂, CH₄, N₂O, particulates, NH₃, NOₓ, SO₂, metals, land occupation and blue
  water, characterized by every EF 3.1 category (checked on a BAFU 2026 project). Until this fix (in 0.1.0) no
  flow was linked to the EF list: the emissions stayed on EXIOBASE's own flows, which no method knows, and an EXIOBASE
  imported that way gives 0 in every EF method (remove it under Start and import it again). bw2io's table of EXIOBASE
  flows becomes `<name> biosphere`; a flow without a counterpart in the chosen list stays there, in EXIOBASE's unit
  (bw2io would scale land in km² and water in Mm³ by 10⁶ to ecoinvent's units while the flow keeps EXIOBASE's unit).
  Unlike bw2io's own import, a flow that is not in bw2io's table is left out and counted instead of breaking the
  import, the PFC and HFC flows (given in CO₂-eq) are linked under the names bw2io gives them, and the new biosphere is
  marked as such.
- PFC and HFC count 1 in every method in kg CO₂-eq, in any spelling of the unit ("kg CO2-Eq" in ecoinvent's methods,
  "kg CO2 eq" in EF 3.1; before, only the first), except the parts biogenic and land use. A method that names a flow
  which no longer exists cannot be written by Brightway; it is left as it is instead of breaking the import.
- bw2io's step that adds those two flows to every method in kg CO₂-eq (factor 1) runs last and is undone if the import
  fails. This changes existing methods of the project.
- **Hybrid LCA:** a model can take inputs in million euro from EXIOBASE next to inputs in kg or kWh from ecoinvent
  (search with the unit filter "Money"; EXIOBASE is always searched). The table then joins the calculation of the model,
  also in "Automatic", as a database the model links to; "Combine several" makes it explicit. The model is solved on its
  own and buys from both backgrounds. Score = sum over the model's purchases of amount × unit score of the bought dataset in
  its own database, plus the model's direct emissions. There is no correction for double counting between the two (a
  tiered hybrid, not an integrated one): what a model buys in euro must not repeat what it buys in kg.
- A sector opened when EXIOBASE is not in the calculation (data sheet, result, Sankey, cross-check) is calculated on its
  table alone, and the data sheet says so.
- **Tests:** a 2-region, 2-sector table in EXIOBASE's file format: import in the app and as a job, dense solver against a
  hand calculation and bw2calc, a hybrid model. Not run with the real EXIOBASE tables here.

## REX (resolved EXIOBASE)

"Add a database", **REX**: the resolved EXIOBASE of Cabernard & Pfister (2021), 189 countries × 163 industries in
million euro; its successor REX3 and an extension with elementary flows are described at the end of this section. REX is
downloaded from Zenodo (a year from 2006 to 2015, 4.1 to 4.9 GB, md5 checked) or read from
`Year_<year>_RMRIO.zip` or its unpacked
folder (`lca_wrench/rex.py`, as a separate process; other years of the same record have the same files). REX carries
nine indicators per sector instead of emissions: material extraction, climate change (kg CO₂-eq), particulate matter
health impacts (DALY), water stress (m³ H₂O-eq), land-use related biodiversity loss (global PDF), value added,
workforce, blue water consumption and land use. The labels (countries with ISO codes, industries) come with the app
(`lca_wrench/data/rex/rex.json`); the MATLAB files are HDF5, read with h5py.

- **Why not like EXIOBASE:** REX 2015 has 587 million coefficients (62 % of a 30,807 × 30,807 matrix). As a full table
  it needs 3.8 GB in single precision and 7.6 GB in double, more than a laptop can spare next to the app for every
  calculation. So the import does the matrix work once, in its own process: the footprint of every sector,
  m = s (I − A)⁻¹. The sectors of each country are solved exactly (189 small matrices), only trade between countries is
  left to a series, summed to a relative change below 10⁻¹⁰, with the footprints by origin country below. REX3 2022
  takes 19 terms; the plain series s + sA + sA² + … would take some 3,000, because one small sector there uses 99 % of
  its own output. With the plain series, used until version 0.2.0 (156 terms for 2015; the results agree to 2·10⁻⁷ on
  REX3), the import of 2015 from the unpacked folder took 150 s and 2.9 GB of memory
  (resident; 3.8 GB peak footprint) on an Apple M-series laptop; from the zip, unpacking (5.6 GB on disk, removed
  afterwards) comes on top.
- **What is stored:** each sector with output (2015: 23,939) is a process of 1 million euro with its own indicators,
  its main inputs from other sectors (each at least 1 % of one of its footprints, at most 50; 2015: 36.5 on average,
  874,637 in all) and the rest of its supply chain as one flow per indicator ("…, rest of the supply chain": the
  footprint minus its own indicators minus the main inputs' footprints). The remainder makes every sector's result
  REX's footprint (to the 7 digits Brightway stores), and contribution analysis and Sankey follow the supply chain
  along the main inputs. In 2015 the main inputs and the sector's own indicators explain 69 % (land use) to 83 %
  (value added) of a footprint (median per indicator), the remainder the rest. The table is solved with the sparse LU
  like a process database (2015, with the processes by origin country: the first result 23 s, 1.5 GB; then
  instant, 0.1 to 0.4 s per method. The fastest of five orderings tried: column orderings take 180 to 200 s).
- **Methods:** one per indicator, family "REX", with both flows of the indicator at 1. The climate flows also count 1 in
  every other method in kg CO₂-eq, any spelling (as EXIOBASE's PFC and HFC), so a hybrid model gets its whole climate
  result in the project's climate method; not in the parts fossil, biogenic and land use, as REX's flow is the total.
  Undone if the import fails.
- **Checks in the import:** the footprints of the world's final demand (Y_RMRIO) against the indicators of all sectors
  with output: 2015 98.5 % (blue water) to 99.9 % (value added); material 99.8, climate 99.9, particulate matter 99.9,
  water stress 98.8, biodiversity 99.6, workforce 99.7, land use 99.4 %. The gap: REX lists inputs from 3,097 sectors
  without output, which carry no footprint. (6,868 sectors have no output; 3,182 of them carry indicators, which no
  footprint can include: up to 1.1 % of the world total, for blue water.) Value added per euro is 1.000 (median), as
  it must be in a closed world table.
- **Notes on the data:** about 4,500 small sectors of REX 2015 buy inputs worth more than their output (sums of the input
  coefficients up to several hundred); their footprint per euro is inflated, and their process says so in its comment.
  Former USSR and the Netherlands Antilles get the former codes SU and AN.
- **Water and land by origin country (regionalized methods):** REX's indicators are flows of its own list, which only
  the REX methods and (climate) the project's climate methods characterize. Blue water and land use are elementary
  flows of the project's flow lists too, so the import links them to the list chosen in the dialog ("Link water and
  land to", the largest list by default; "do not link" leaves them out): ecoinvent's "Water, unspecified natural
  origin" (natural resource, in water) and "Occupation, unspecified" (natural resource, land), in EF 3.1's list the
  flows the mapping leads to ("water", "unspecified" land occupation). Methods with factors by location (regional.py)
  then value them where they arise: water in AWARE 2.0, EF 3.1 water use, LC-IMPACT and GLAM; land in EF 3.1 land use
  and GLAM (LC-IMPACT's land stress has no factor for unspecified occupation). A factor follows the
  location of the process, though, and the rest of a sector's supply chain (2015: median 27 % of the blue water and
  31 % of the land footprint) lies to 95 % (median) outside the sector's country: valued at the buyer's country the
  sectors' results would be off by 27 % (water) and 22 % (land) in the median, at the world average by 11 % and 27 %.
  So the rest of these two indicators comes from processes by origin country, "Blue water consumption, rest of the
  supply chain" and "Land use, rest of the supply chain" in each country (2015: 347), each with one unit of REX's
  rest flow and of the linked flow. A sector buys from every country with at least 0.1 % of its rest, the smaller
  ones together from "other countries" (GLO, valued with a method's global factor). The split comes from the
  footprints of what arises in each country alone, in the same calculation (387 rows instead of 9): what arises in
  country c minus the sector's own indicator (if it is in c) minus what its main inputs bring from c. Summed over the
  countries this is the rest itself, so REX's own methods give REX's footprints as before. 2015: 1.91 million inputs
  for blue water and 2.15 million for land; the database's matrix file grows from 26 to 111 MB. Many columns that
  take inputs from a few rows would slow the sparse LU down (44 s instead of 24 s with origins of at least 1 %), so
  the engine solves columns without inputs apart first (engine.LeafLU, exact): 23 s with all of them. Checked against
  the exact result by origin country, sum over c of CF_c M_c, with REX's own factors by country (water stress per
  m³ of blue water, biodiversity loss per m²a, each the country's mean; the world mean as global factor) for all
  23,900 sectors: water median 0.64 %, 99th percentile 1.7 %, at most 9.5 %; land 0.93 %, 4.6 %, 13 %; the world
  total to 0.1 %. What remains is "other countries" at the world mean. REX's own water stress and biodiversity
  indicators are finer still (by sector within a country: per m³ of blue water, water stress differs between the
  sectors of one country by a median 1.4 times the country's mean, biodiversity loss per m²a by 2.7 times), so with
  those factors by country a sector's result differs from REX's indicator by 5.5 % (water) and 5.8 % (land) in the
  median, 23 % at the 90th percentile; a method by country gives what that method says. The other indicators
  (material, particulate matter …) stay REX's own: an EF 3.1 single score of a REX sector covers climate change,
  water use and land use.
- **Other database** finds the sector of the dataset's own country in REX (not a rest-of-world region as in EXIOBASE).
- **Tests:** a table in REX's own file format with its labels (seven sectors): footprints against a matrix inverse,
  main inputs and remainder, the app's calculation of every indicator, a hybrid model, "Other database", removal, and
  the import as a job from a zip; linked to a flow list, water and land with factors by country against the exact
  result by origin country (matrix inverse), and with "other countries" at the global factor; engine.LeafLU against
  SuperLU, as is and transposed. The real 2015 file was imported with the same code (see above for its numbers), and
  the app's results for six sectors (all nine indicators) matched the import's footprints to 5·10⁻⁸.

### REX3 and its open LCI and social extension

**REX3** (Resolved EXIOBASE version 3, Cabernard & Pfister, [Zenodo](https://doi.org/10.5281/zenodo.10354283),
CC BY 4.0) is offered next to REX for the years 1995 to 2022, about 4.4 GB each, or from a downloaded
`REX3_<year>.zip` or its folder. It has the same 189 countries, 163 industries and nine indicators and becomes the same
kind of database; its files differ (a dense table `T_REX3.mat`, output taken as x = T 1 + Y 1, the order of countries
and industries in `data/rex/rex3.json`).

For **2022** and a project with BAFU 2026 the dialog also offers the **open LCI and social extension**, version 3
(13.3 MB from the public folder of
[mrio-browser](https://github.com/stephan-pfister/mrio-browser/tree/2f5a63aeb491c482c5771f92ad88648919bfd293/public)
at this commit, each file checked against its SHA-256):

- **Elementary flows:** every sector carries 2,608 flows of EF 3.1, made of BAFU 2026 inventories and HESTIA's on-farm
  emissions. Each flow is anchored on EXIOBASE's and REX3's own accounts — on the account of the same compartment and
  impact category where EXIOBASE does not report the flow itself, or on an explicit activity such as metal mined, kWh
  of nuclear power or kg of an active ingredient (version 2 scaled everything on REX3's own indicators). The
  pollutants for which a national inventory exists are pulled to it, per country and group of sectors;
  `extension/national_totals.csv` lists every group. How the flows are made, how uncertain they are and what they lack
  is described in the `README.md` of `public/v3` there; EXIOBASE makes the extension as a whole share-alike
  (CC BY-SA 4.0). A sector's own flows and, per flow, the rest of its supply chain are stored
  with it, so every method on these flows gives the sector's whole footprint. Because the rest carries no country, a
  method with factors by location values it at the sector's own country; water and land are not linked by origin
  country here, and REX's climate flows are not added to other methods, so nothing counts twice.
- **Two factors:** version 3 publishes the flows not as one matrix but as the ratios R (flows × anchors) and the
  accounts B (anchors × sectors); `read_extension` multiplies them out (F = R B, 0.1 s), which is why 11 MB of
  download becomes a 70 MB matrix. The published final-demand emissions `F_Y_REX_v3.npz` (what households and other
  final demand emit directly, per country) are **not** read: REX's sectors have no process for final demand. So the
  footprints published in `public/v3/results` are not what this database gives — they are industry plus final demand,
  and final demand is up to 24 % of the Swiss total, depending on the category (nothing for climate change: biogenic,
  8.5 % for land use, 13.7 % for climate change, 23.8 % for non-carcinogenic human toxicity from organics). The
  database reproduces the `v3 (industry)` column of `results/footprint_Switzerland.csv`, not the `v3 total` one.
- **From a folder instead of the download:** the dialog takes the `public/` folder of a checkout of the
  repository, or the checkout itself, and reads the five files from there. Nothing is downloaded and nothing is
  checked against a checksum — the folder is the reader's own. Every file has to be there, which the dialog says
  before the import starts, naming the folder it looked in and one file it misses. Because those files are not the
  pinned commit, the database records the folder in place of that commit, so a project never claims a commit whose
  bytes nobody checked. This is the way in whenever the repository cannot be reached: while it is private the
  download answers 404, and the error says to give a folder.
- **Social indicators** from ILOSTAT (CC BY 4.0): workers, fatal and non-fatal occupational injuries, informal
  employment, hours worked, child labour, and employment weighted with a risk score after Zimdars et al. (2018); one
  method each, family "REX social (ILO)".
- **Size:** 27,280 sectors with output, 965,417 inputs between them. Version 2 of the extension wrote 38.3 million
  values of elementary flows; version 3, with 2,608 flows instead of 1,602 and 2,607 of them with a value, writes
  70.7 million. The arrays that grow with the flows are 1.4 GB larger, so the import asks for a computer with
  14 GB and should need about 11 GB: version 2 needed about 9 GB, and the peak of version 3 has not been measured.
- **Measured with version 3** (1 January 2027): the import of the unpacked files, with the extension read from a
  folder whose five files have the checksums the code carries, took 14 minutes on a Windows laptop; the project folder
  with BAFU 2026 and HESTIA was 2.4 GB afterwards, and the first calculation took 64 s to set up its matrices.
  - The Swiss consumption footprint calculated in the project equals the `v3 (industry)` column of the published
    `results/footprint_Switzerland.csv` in all 25 categories of EF 3.1: to 0.02 % in 24 of them and to 0.06 % for
    climate change from land use and land use change (median 0.003 %). The six social indicators published for
    Switzerland agree to 0.002 %.
  - The footprints of the world's final demand, solved on the stored database without the app's engine, come to 99.4 to
    100.0 % of the direct amounts of all sectors for the 16 indicators and to 99.6 to 100.0 % for the 2,607 flows with
    a value (median 99.97 %).
  - 6,390 small sectors buy inputs worth more than their output, and their process says so.
- **Checked on the files of version 3 themselves:** the two factors multiply out to 2,608 × 30,807 in REX3's own
  order, every flow is one of BAFU 2026's, no value is negative or missing, and the five pinned files on GitHub are
  byte-for-byte the ones whose checksums the code carries.
- **Tests:** a small REX3 table in its own file format with an extension of its own, published as two factors: the
  app's result of every sector for a method on the flows and for the social indicators against a matrix inverse,
  REX's climate flows left out of other methods, removal. Two tests of their own for the reading: the factors are
  multiplied out, and factors that do not fit each other, a table of another width and a missing file are refused.

## HESTIA: crops on BAFU 2026

"Add a database", **HESTIA: crops by country**, offered when the open project has BAFU 2026 (or ecoinvent 3.13, below):
[HESTIA](https://www.hestia.earth) (University of Oxford) publishes aggregated agri-food life cycle data under
CC BY 4.0 in the public bucket `s3://hestia-aggregated-data`
([Registry of Open Data on AWS](https://registry.opendata.aws/hestia-aggregated-data/); a release arrives there 182
days after its version date). LCA Wrench adds one release, prepared as a Brightway database, to a project with
BAFU 2026 (`lca_wrench/hestia.py`).

- **The prepared file** for the release of 2026-04-30 (`hestia-2026-04-30.json.gz`, 3 MB) holds the database
  `hestia-2026-04-30`: 684 datasets of crops and processed crops (flour, oil, meal, bran …) by country, each from the
  latest period HESTIA aggregates, with a world average where HESTIA has one. The on-farm emissions are EF 3.1
  elementary flows (`ef-3.1-biosphere`, 140,642 exchanges). Fertilisers, fuels, electricity, machinery, pesticides,
  lime and processing chemicals come from `bafu-2026` (7,725 exchanges); seed and the crops a processing step takes
  come from the database itself (1,306). Multi-output cycles (grain and straw, oil and meal, rice milling) are split by
  economic allocation as PEF asks, pesticides follow PEF's default split (90 % to agricultural soil, 9 % to air, 1 %
  to fresh water), manure and compost carry no burden. The file is made outside LCA Wrench by a pipeline of the
  authors, from HESTIA's aggregated cycles and BAFU 2026 only (no ecoinvent). Its format is Brightway's write format
  as gzipped JSON, `{"<database>|<code>": dataset}`; the links to BAFU carry name, product, unit and location besides
  the key.
- **Downloaded in the app:** LCA Wrench publishes the prepared files with its site data, as a GitHub release
  ([stephan-pfister/lca-wrench-site-data, release hestia-2026-04-30](https://github.com/stephan-pfister/lca-wrench-site-data/releases/tag/hestia-2026-04-30),
  CC BY 4.0, each with a README on how it was made and how to cite it). "Download" in the dialog fetches the variant
  chosen (below; 3,180,082 and 3,195,302 bytes), checks its size and SHA-256 before it is read (`hestia.PUBLISHED`;
  another file is refused and nothing is written) and removes the download after the import. The same checksums are
  the ones the link tables onto ecoinvent 3.13 and the citation's access date are made for.
- **Two variants, side by side if wanted:** the same 367 HESTIA cycles, links to BAFU 2026, economic allocation and
  pesticides, made by the same script of the authors
  ([pef_pipeline/hestia_db.py](https://github.com/stephan-pfister/mrio-browser/tree/74a4e6af5bb83f0f9a222409bfac0453decad8d5/pef_pipeline/hestia_db.py), `--rules pef` or
  `--rules hestia`). They differ in two on-farm emissions that HESTIA reports and the PEF rules leave out:

  | | `hestia-2026-04-30`: **PEF rules** | `hestia-2026-04-30-original`: **as HESTIA reports it** |
  |---|---|---|
  | Carbon gains from land-use and management change | not credited (PEF) | credited as negative CO2, land use change: 63 exchanges, 44 of the 367 cycles |
  | N lost with eroded soil | left out: N to water as nitrate leaching only, as PEF, ecoinvent and Agribalyse count it | total N to fresh water ("Nitrogen, Total (excluding N2)"): 223 exchanges, 169 cycles, up to thousands of kg N per cycle |
  | Split datasets | "PEF-allocated to …" | "allocated to …" |

  Pesticides are the same in both: HESTIA's own model for them is the PEFCR Guidance 2017 split (90 % to agricultural
  soil, 9 % to air, 1 % to fresh water), which the PEF variant applies too. **Caution**, in each database's metadata
  (`caution`, with `code`: the script at the commit used) and in the dialog: the variant as HESTIA reports it is not
  PEF-compliant, and the N with eroded soil can dominate marine eutrophication of the crops concerned; for PEF or EF
  studies take the variant with PEF rules. That one is not an official EF-compliant dataset either: BAFU 2026 below it
  is not EF-compliant, so a PEF study on it needs the usual disclaimer. Neither HESTIA nor BAFU has reviewed either
  preparation. A database's variant is known by its file's checksum, else by its name (`…-original`). A file of one's own can still be chosen ("Own prepared file": "Choose
  file …", copied to the server like EXIOBASE's) or its path typed in.
- **Checked before anything is written:** the file (one database named `hestia…`, each dataset with exchanges, each
  exchange a link, a type and a finite amount); the project (BAFU 2026 as LCA Wrench imports it: `bafu-2026` and
  `ef-3.1-biosphere`, and no database of the file's name yet); every link (the dataset is in the project or in the
  file; a technosphere input is a process with the name, product, unit and location the file gives, a biosphere
  input an elementary flow). A project without BAFU 2026 is refused at once, with the reason. Links that do not fit
  are counted and the first ones named, and nothing is written. A failed import removes what it wrote. On a project
  made by LCA Wrench's BAFU 2026 import all 149,673 links of the 2026-04-30 file resolve, and the 7,725 links to BAFU
  have the name, product, unit and location of the dataset they point to.
- **Background data:** a database that links into another process database is a model for LCA Wrench (shown read-only
  when not made in LCA Wrench). The import marks HESTIA in its metadata (`"lca_wrench": {"kind": "lci", "background":
  true, "source": "hestia", "release": …, "file": {"name": …, "sha256": …}}`), so it stays background data as long as
  everything it links into is background data (`engine.database_roles`). Its datasets are read-only like BAFU's (copy
  one into an own model to change it), the search finds them as inputs for own models, and the automatic choice
  calculates with BAFU 2026 and HESTIA. However HESTIA is chosen (one database, or combined), BAFU 2026 below it comes
  along as itself, not as a counterpart found elsewhere (`engine.with_bases`). With BAFU 2026 alone chosen, the search
  still finds HESTIA's datasets (BAFU has none of them), and a model that takes one brings HESTIA into its calculation
  ("For inputs without a counterpart, also calculated with: …").
- **Removing:** under Start, "Remove an added database", like premise scenarios and EXIOBASE; refused while a model
  uses it.
- **Linked to ecoinvent 3.13 instead:** in a project with ecoinvent 3.13 cut-off as Brightway imports it
  (`ecoinvent-3.13-cutoff` and `ecoinvent-3.13-biosphere`), the dialog offers HESTIA too, with "Link to". LCA Wrench
  ships a link table for the 2026-04-30 file (`lca_wrench/data/hestia/links-ecoinvent-3.13-cutoff.json`, for that file
  only, known by its checksum; its README says how it was made). By codes only, it names for each of the 67 BAFU
  inputs the ecoinvent dataset for the HESTIA dataset's country (else the smallest region around it that has the
  product, else RoW, else GLO; 812 links) with the factor between their units (natural gas MJ → m3), and for each
  EF 3.1 flow the ecoinvent flow (670 of 730). The import writes `hestia-2026-04-30 [ecoinvent-3.13-cutoff]`: the
  inputs from the user's ecoinvent (amounts times the factor, their spread along), the emissions as ecoinvent flows,
  and the links within HESTIA to the new database. The 60 flows without a counterpart (pesticides, co-formulants and
  fertiliser salts ecoinvent's flow list lacks in that compartment, 7 % of the emission exchanges) are left out,
  counted in the message and in `changes`. **On-farm water** (irrigation, water taken from rivers, lakes and the
  ground) is booked as ecoinvent books water: the water taken, plus 60 % of it as water to air (evaporated) and 40 %
  as water back to where it came from. ecoinvent's water use methods count what evaporates, so without this the
  on-farm water would count as no water use; EF 3.1 on BAFU 2026 counts all water taken. The 60 % is an assumption
  of the authors for irrigation, not a figure of HESTIA; it is named in the dialog, in each added exchange's comment
  and in `changes`, and `lca_wrench/data/hestia/README.md` says how to make the table with another share. With LCA
  Wrench's regionalized water use (AWARE by watershed, [features.md](features.md#factors-by-location-regionalized-impact-assessment)), the evaporated water gets the
  factor of the HESTIA dataset's country. It is background data on top of ecoinvent, like HESTIA on BAFU 2026, and
  needs no BAFU 2026. Another file, or a project without both ecoinvent databases, is refused, writing nothing. The
  table holds no ecoinvent data (no names, amounts or results); the authors made it with their licensed ecoinvent.
  The database it makes, and its results, stay on the user's computer (ecoinvent's EULA).
- **On another background (ecoinvent, for example):** HESTIA moves like a model, with "Other database" and "Move to
  this background" ([features.md](features.md#other-database-the-same-product-with-another-background-database)), in a
  project that has BAFU 2026, HESTIA and the other database. "Other database" compares a HESTIA product as a model's
  product, by what HESTIA takes from BAFU 2026 (the 2026-04-30 file uses 67 BAFU datasets: fertilisers per nutrient,
  unspecified pesticide, diesel, natural gas, machinery, tap water …). Their counterparts are reviewed there once (sure
  ones by code or by name, product, location and unit; the others confirmed by hand or loaded from a mapping file).
  "Move the database to this background …" then makes a copy, `hestia-2026-04-30 [<target>]`, whose inputs come from
  the counterparts and whose links within HESTIA go to the copy; its emissions (730 distinct EF 3.1 flows) move to the
  target's flow list where they have a counterpart (`crosswalk.flow_counterparts`). Inputs and emissions without one
  stay with BAFU 2026 and EF 3.1, and are listed. The copy is background data on top of the target, with HESTIA's
  licence, citation and mark and the move noted in `changes`; the original stays, and one undo removes the copy
  (`lca_wrench/relink.py`). A HESTIA database moved onto ecoinvent, its results and the reviewed mapping file stay on
  the user's computer: ecoinvent's licence (EULA) does not allow passing them on. LCA Wrench's own tests move HESTIA
  onto a made-up second background only.
- **Credit:** the database's metadata hold `license` (CC BY 4.0) with `license_url`, `citation` (the registry's
  "How to Cite", word for word: *HESTIA Aggregated Agri-food Life Cycle Assessment (LCA) Data was accessed on DATE
  from https://registry.opendata.aws/hestia-aggregated-data.*, DATE being the day the release was taken from the
  bucket), `source` (with the release) and `changes` (what the preparation did to HESTIA's data). For the prepared
  file of the 2026-04-30 release, known by its checksum, DATE is filled in: 2026-12-11 (`hestia.ACCESSED`); another
  file keeps DATE for the user to fill in. See the table at the end.
- **Tests:** `tests/test_hestia.py`, on a miniature of BAFU 2026 with a made-up file in the same format: the import as
  a job and through the API (with the file chosen in the browser, and downloaded: checked against its size and
  checksum, a wrong file refused, nothing downloaded for a project without BAFU 2026), metadata, the roles of HESTIA and of databases
  around it, the automatic, single and combined choices (also HESTIA pulled in by a model under another background,
  with BAFU 2026 below it named for the factors by location), search, scores by hand and against bw2calc, the refusals (no
  BAFU 2026, links that do not fit, not a prepared file, a database that exists), a failed write leaves nothing,
  removal, repair.py, the move onto a made-up second background with a flow list of its own (two inputs by
  name, product, location and unit, a suggestion that stays, one emission into the other flow list; the copy's score
  by hand, undo), and the link onto that background by a made-up table (a factor, flows left out and counted, the
  score by hand, another file refused by its checksum). `tests/test_bafu2026.py`: a made-up file on the real BAFU 2026, against bw2calc.
  `tests/test_browser.py`: the dialog offers HESTIA only in a project with BAFU 2026 (or a background a link table
  leads to). The real file of 2026-04-30 was
  imported through the dialog into a project made by LCA Wrench's BAFU 2026 import (about 20 s); LCA Wrench's results
  for all 684 datasets in eight EF 3.1 categories equal the scores the preparing pipeline computed with bw2calc (to
  10⁻¹²).

## Removing an added database

Under Start, "Remove an added database" lists the databases LCA Wrench added itself: premise scenarios, EXIOBASE,
REX and HESTIA (marked in the database's metadata). Removing one is refused while a model or another database uses it. EXIOBASE
and REX take their own biosphere database (`<name> biosphere`), the factors their import added to the methods (REX:
also its own methods, when no other REX database is left in them), and their matrix file along. It cannot be undone; the database can be imported again. ecoinvent, BAFU and databases from elsewhere cannot be
removed in the app. Checked in `tests/test_backgrounds.py` and `tests/test_hestia.py`.

## Repairing an empty database list

If a project cannot be opened because its `databases.json` is empty or broken, LCA Wrench says so and does not start on
it. The data themselves (activities and exchanges in `lci/databases.db`, matrices in `processed/`) are intact, and
`lca_wrench/repair.py` rebuilds the list from them:

```bash
.venv/bin/python -m lca_wrench.repair "<project>"            # shows the rebuilt list, writes nothing
.venv/bin/python -m lca_wrench.repair "<project>" --write    # writes it, then reprocesses the databases
```

The rebuilt list contains every database with activities, plus LCA Wrench's empty model databases; backend `iotable`
for EXIOBASE (its exchanges live only in its datapackage), else `sqlite`; dependencies from the exchanges (EXIOBASE:
from the rows of its matrices); LCA Wrench's tags for premise scenarios (from the name), EXIOBASE and HESTIA. HESTIA
is known by the mark its import (or a move onto another background) writes on each of its datasets
(`lca_wrench_background`), not by its name: it gets its mark, licence, citation and `changes` back as they were, also
when linked to ecoinvent or moved, and a model from elsewhere whose name begins with "hestia" stays a model. Only
descriptive fields such as "format" are lost (HESTIA's come back too). The broken file is kept as `databases.json.broken-<time>`, a readable list is never
overwritten, and `--drop "<database>"` removes a database left by a failed run. On Windows use
`.venv\Scripts\python.exe`. Tested in `tests/test_backgrounds.py` (a project with models, a scenario and EXIOBASE: same
backends and dependencies after the repair), `tests/test_hestia.py` (HESTIA's mark and credit come back, for the
database as imported, linked and moved; a "hestia…" model stays a model).

## Licences and citing data

LCA Wrench is BSD 3-Clause licensed (see [LICENSE](../LICENSE)). The installers download Python, uv and the packages of
`requirements-lock.txt` when they run; none of them is part of this repository or of the zip files. Each comes under its
own open licence: mostly MIT, BSD or Apache 2.0 (Brightway, FastAPI, sentier-brightway, premise), LGPL for py7zr and
pyxlsb (used unchanged by bw2io), MPL 2.0 for certifi and tqdm, the PSF licence for Python. The fonts IBM Plex Sans and
Mono (SIL Open Font License 1.1) are bundled in `lca_wrench/static/fonts/`.

ecoinvent needs a licence of its own; premise's scenario data need a key from its authors and may not be passed on.
The test data in `tests/` are made up. When publishing results, cite what was used:

| Used | Cite |
|---|---|
| BAFU:2026 (required wording) | "Source: Life Cycle Inventory database of the Swiss Federal Administration, BAFU:2026." |
| BAFU:2025 | "Source: Life Cycle Inventory database of the Swiss Federal Administration, BAFU:2025." |
| EF 3.1 | European Commission, Joint Research Centre (2023): Updated characterisation and normalisation factors for the Environmental Footprint 3.1 method. Publications Office of the EU. https://doi.org/10.2760/798894 |
| Ecological scarcity 2021 (UBP) | FOEN (2021): Swiss Eco-Factors 2021 according to the Ecological Scarcity Method. Federal Office for the Environment, Bern, Environmental studies no. 2121. |
| ecoinvent | Wernet, G. et al. (2016): The ecoinvent database version 3 (part I): overview and methodology. Int J Life Cycle Assess 21(9), 1218–1230. https://doi.org/10.1007/s11367-016-1087-8 |
| EXIOBASE 3 (CC BY-SA 4.0) | Stadler, K. et al. (2018): EXIOBASE 3: Developing a time series of detailed environmentally extended multi-regional input-output tables. J Ind Ecol 22(3), 502–515. https://doi.org/10.1111/jiec.12715 |
| REX (CC BY 4.0) | Cabernard, L., Pfister, S. (2021): A highly resolved MRIO database for analyzing environmental footprints and Green Economy Progress. Sci Total Environ 755, 142587. https://doi.org/10.1016/j.scitotenv.2020.142587. Data: https://doi.org/10.5281/zenodo.3993659 |
| REX3 (CC BY 4.0) | Cabernard, L., Pfister, S.: Resolved Exiobase version 3 (REX3). Zenodo, https://doi.org/10.5281/zenodo.10354283 |
| Open LCI and social extension of REX3 2022, version 3 (CC BY-SA 4.0) | github.com/stephan-pfister/mrio-browser, folder `public/` (commit 2f5a63a): BAFU 2026 inventories and HESTIA's on-farm emissions anchored on the accounts of REX3 and EXIOBASE 3 and on explicit activities; ILOSTAT (CC BY 4.0) social indicators. Because EXIOBASE 3 (CC BY-SA 4.0) is in the accounts, the extension as a whole is a derived work of EXIOBASE: share it under the same terms. |
| HESTIA aggregated data (CC BY 4.0) | As the Registry of Open Data on AWS asks: "HESTIA Aggregated Agri-food Life Cycle Assessment (LCA) Data was accessed on DATE from https://registry.opendata.aws/hestia-aggregated-data." (DATE: when the release was taken from the bucket; 2026-12-11 for the prepared file of the 2026-04-30 release). Name the release (e.g. 2026-04-30) and that it was prepared for BAFU 2026 (inputs linked to BAFU 2026, economic allocation). HESTIA: https://www.hestia.earth, University of Oxford |
| premise | Sacchi, R. et al. (2022): PRospective EnvironMental Impact asSEment (premise). Renew Sustain Energy Rev 160, 112311. https://doi.org/10.1016/j.rser.2022.112311 |
| Regionalization layer (CC BY 4.0) | Sonderegger, T., Pfister, S., Oberschelp, C. (2020): Layer for regionalized LCA data (LCI) and characterization factors (LCIA). Mendeley Data, v2. https://doi.org/10.17632/8zxc3kzwxj.2 |
| PM health impacts by unit | Oberschelp, C., Pfister, S., Hellweg, S. (2020): Globally regionalized monthly life cycle impact assessment of particulate matter. Environ Sci Technol 54(24), 16028–16038. https://doi.org/10.1021/acs.est.0c05691 |
| AWARE 1.2 per watershed | Boulay, A.-M., Bare, J., Benini, L. et al. (2018): The WULCA consensus characterization model for water scarcity footprints: assessing impacts of water consumption based on available water remaining (AWARE). Int J Life Cycle Assess 23, 368–378. https://doi.org/10.1007/s11367-017-1333-8 |
| LC-IMPACT 1.3 and AWARE 2.0 per unit of the layer (CC BY 4.0) | LC-IMPACT 1.3: Verones et al. (2020), https://doi.org/10.1111/jiec.13018, data https://doi.org/10.5281/zenodo.6200606. AWARE 2.0: Seitfudem, Berger, Müller Schmied, Boulay (2025), https://doi.org/10.1111/jiec.70023, data https://doi.org/10.5281/zenodo.15133241. Both as read from the LCA Wrench site data, release 2 |
| Land use per ecoregion (CC BY 4.0) | Scherer, L., Rosa, F., Sun, Z. et al. (2023): Biodiversity impact assessment considering land use intensities and fragmentation. Data: Zenodo, https://doi.org/10.5281/zenodo.10114493 |
| GLAM (CC BY 4.0, beta) | UNEP Life Cycle Initiative: Global Impact Assessment Method (GLAM), beta release of 24 June 2026. Zenodo, record 20630461. The beta "is not intended to be cited": name the release used. |
| Common methods (ecoinvent's LCIA implementation 3.9, shipped with bw2io) | Cite each method's own publication, e.g. ReCiPe 2016: Huijbregts, M.A.J. et al. (2017): ReCiPe2016: a harmonised life cycle impact assessment method at midpoint and endpoint level. Int J Life Cycle Assess 22, 138–147. https://doi.org/10.1007/s11367-016-1246-y; Ecological Scarcity 2021 as above; and name the implementation: ecoinvent LCIA implementation v3.9 |
| Flow mapping ecoinvent ↔ EF 3.1 (CC BY 4.0) | Mutel, C. and the UNEP Economy Division GLAD mapping task force (2025): ecoinvent-3.11-biosphere-EF-3.1-biosphere, version 1.0.0, randonneur_data. https://github.com/brightway-lca/randonneur_data (based on https://github.com/UNEP-Economy-Division/GLAD-ElementaryFlowResources) |
| Brightway | Mutel, C. (2017): Brightway: An open source framework for Life Cycle Assessment. J Open Source Softw 2(12), 236. https://doi.org/10.21105/joss.00236 |
| Activity Browser | Steubing, B. et al. (2020): The Activity Browser — An open source LCA software building on top of the brightway framework. Software Impacts 3, 100012. https://doi.org/10.1016/j.simpa.2019.100012 |

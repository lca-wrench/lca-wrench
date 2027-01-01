# Changelog

## Unreleased

### New

- **REX3** (Resolved EXIOBASE version 3, Cabernard & Pfister, doi:10.5281/zenodo.10354283, CC BY 4.0): "Add a
  database" → REX offers REX3 next to REX, the years 1995 to 2022 from Zenodo (about 4.4 GB each) or a downloaded
  `REX3_<year>.zip` or its folder. Same database as REX (sectors with their main inputs and the rest of the supply
  chain, the nine indicators); REX3's own order of countries and industries (`data/rex/rex3.json`), its table read
  from the dense `T_REX3.mat` (x = T 1 + Y 1).
- **Open LCI and social extension of REX3 2022, version 3**: with REX3 2022 in a project with BAFU 2026, every sector
  also carries 2,608 elementary flows of EF 3.1 (BAFU 2026 inventories and HESTIA's on-farm emissions, anchored on
  the accounts of REX3 and EXIOBASE — on the account of the same compartment and impact category where EXIOBASE does
  not report the flow itself — or on an explicit activity such as metal mined or kg of an active ingredient, and
  pulled to a national inventory where one exists; CC BY-SA 4.0, because EXIOBASE is in it, from the public folder of
  github.com/stephan-pfister/mrio-browser at a pinned commit, checked against
  sha256), its own and the rest of its supply chain per flow, so every method on these flows (EF 3.1, also with
  factors by location) gives the sector's whole footprint; and seven social indicators from ILOSTAT (workers, fatal
  and non-fatal injuries, informal employment, hours worked, child labour, risk-weighted employment after Zimdars et
  al. 2018), with a method each (family "REX social (ILO)"). REX's climate flows are then not added to other methods
  and water and land are not linked, so nothing counts twice. Version 3 publishes the flows as two factors, ratios ×
  accounts, which the import multiplies out: 11 MB of download for a 70 MB matrix. About 71 million values of
  elementary flows, so the import asks for a computer with 14 GB of memory. The extension can also be read from
  the `public/` folder of a checkout (or from the checkout itself) instead of being downloaded, for a repository
  that cannot be reached.

### Changed

- **REX import**: footprints are solved exactly within each country and only trade between countries is summed as a
  series. REX3 2022 takes 19 terms instead of some 3,000; the results are the same (to 2·10⁻⁷).

## 0.2.0

Everything since 0.1.0. A 0.1.1 was prepared but not released; its fixes are part of this release.

**Monte Carlo results with the same seed differ from 0.1.0.** This is intended: in 0.1.0 every database got the same
random draws, so uncertain values in separate models were perfectly correlated, and comparing two alternatives
("A better than B") was wrong. Deterministic results (scores, contributions, inventories) are unchanged, except
where completed factors no longer apply (see Changed) and where a fix says so (see Fixes: EXIOBASE on EF 3.1 flows,
"Other database", common methods on BAFU 2025 and 2026).

### New

- **Several products and allocation**: processes with several products, stored as the Activity Browser 3 stores them
  (bw_functional). Allocation in equal parts, by a property all products have (mass, energy, price …) or by hand, and
  "Compare allocations" with every way side by side. "+ Product" on a process makes a model of this format; undo
  stores it in the classic format again. Results equal to bw2calc on bw_functional's processing. New dependency:
  bw_functional 0.1.1.
- **Single scores**: EF 3.1 normalized and weighted, ReCiPe 2016 endpoint in points (normalization of RIVM v1.1, with
  land use), the total of ecological scarcity in UBP and EPS 2020d's monetized total (ecoinvent's methods), each with
  its parts by category; a warning when a set's methods do not cover a product's elementary flows. The method choice
  and the method dialog of a calculation setup list the families with a single score in a section of their own.
- **Factors by location** (regionalized impact assessment): a flow's factor where the process is.
  - By country: EF 3.1's country factors from the JRC workbook, also for ecoinvent's EF 3.1 methods; a region
    weighs its countries by EXIOBASE output, the rest of the world by GDP; EXIOBASE's rest-of-world regions as
    locations.
  - By spatial unit of the universal regionalization layer: AWARE 1.2 per watershed (also as a method of its own),
    AWARE 2.0 and LC-IMPACT 1.3 per unit, health impacts of particulate matter (Oberschelp et al. 2020), land use per
    ecoregion (Scherer et al. 2023), GLAM's toxicity by freshwater type.
  - A process's place on a map of the layer, with a search for places and postcodes (OpenStreetMap, only when
    allowed); new processes and copies take a point.
  - The result by location, and a map of where the impact arises. Factors by location also apply in the sensitivity
    analysis and on both sides of "Other database".
- **Map of the result: hot spots.** The colour scale is tuned above the map: logarithmic with its range (1 to 8 powers
  of ten), linear, or by rank (five steps with as many countries each); "Highlight" keeps only the countries from a
  share of the impact (0.1 to 20 %) in colour, counts them with their share together and rings those too small to see.
  The legend gives the values at both ends. The choice is kept in the browser. The countries are drawn without
  borders (each outlined in its own colour), so the colours are easier to read; a country shows its outline only
  under the mouse.
- **Open data in the app**: Start → Impact methods → "Download open data …" fetches the regionalization layer and the
  openly licensed factor data where they are published, checks size and checksum and loads them, one by one or all
  at once. The methods are written into the open project.
- **Methods**: each category shows the spatial resolution of its factors (🌐 global, 🏳 by country, 🗺 by spatial
  unit); regionalized methods form a section of their own; methods their source does not recommend, or wants used
  with care (GLAM beta), are marked.
- **Editing impact methods**: a method's factors are listed with flow, compartment, unit and location (from the
  result, or Start → Impact methods). A method of the project is read-only and offers "Copy to edit": an own method
  ("Own methods" · category · indicator) with every row, also those by location and by spatial unit. In the copy,
  factors are changed in the list, flows added through the flow search or removed, factors for a country added or
  removed, name and unit changed, and the method deleted; each change is a step that can be undone, and every result
  shows it at once. Calculation setups are renamed along or lose a deleted method. The factor list is exported and
  imported as CSV or Excel (bw2io's LCIA columns, or database and code); lines that do not match are listed.
- **Common methods in any project**: Start → Impact methods → "Common methods (ReCiPe, UBP, EPS …) …" writes
  ecoinvent's LCIA implementation 3.9, as bw2io ships it (44 families: ReCiPe 2016, Ecological Scarcity 2021, EPS
  2020d, IMPACT 2002+, CML 2016, EDIP, TRACI, USEtox, IPCC, cumulative energy demand …), into the open project, onto
  its flow lists: ecoinvent's by UUID, EF 3.1 (BAFU 2026) through the flow mapping with fuels per MJ, ores by metal and
  the stratosphere, BAFU 2025's by name. So a BAFU 2026 project gets the single scores in ReCiPe points, UBP and EPS
  euro. Checked against sentier's EF 3.1: ecoinvent's EF v3.1 written this way gives the same in 12 of 16 categories,
  90–97 % for toxicity; water methods get only part of BAFU 2026's water consumption and are marked "use with care".
  A family the project has from elsewhere is not offered; written families can be removed again.
- **Result**: method and impact category can be changed in the head of the result. Results are written in scientific
  notation (1.23E-04).
- **Climate over time**: a new tab in Result keeps every greenhouse gas in the year it is emitted and characterizes
  it with the IPCC AR6 functions of dynamic_characterization (Levasseur et al. 2010): radiative forcing per year by gas,
  cumulative forcing and the dynamic GWP for a chosen horizon, up to a fixed end year or per emission, next to the
  static result of a climate method. Inputs and emissions of own models get a timing in the data sheet (column
  "Timing": a delay and a duration in years, e.g. use over 20 years, end of life after 50), as a step that can be
  undone and kept in the Excel export; background data count in the year of purchase, with the greenhouse gases of
  their supply chain from the factorization the static result uses. Checked against dynamic_characterization called
  directly. New dependency: dynamic_characterization 2.0.1 (with matplotlib).
- **Supply chain, a step down**: a click on a process in the supply chain tree lets the tree start there, with its
  amount on that branch; its shares and the cutoff then refer to that process, and the line above the tree gives its
  share of the whole result. Step by step deeper than the depth chosen; the path back up is above the tree. The
  product itself, or a process without inputs, is only selected, as before.
- **Other database**: scenarios and EXIOBASE are scored on their own data, EXIOBASE with proxy sectors; the same name,
  product, location and unit count as a sure match.
- **Move a model to another background**: in "Other database", "Move model to this background …" relinks a model's
  inputs for good to the matches reviewed there (ecoinvent 3.10 → 3.12, BAFU ↔ ecoinvent, onto a premise scenario),
  as a copy "Model [target]" with the models it uses; the original stays, one undo step removes the copy. Sure and
  confirmed matches move with their unit factor (and price, for EXIOBASE); unconfirmed suggestions and inputs without
  a counterpart stay and are listed; direct emissions move to the target's flow list. A preview comes first; the
  result checks the copy's score against the comparison. Models with parameters or several products per process are
  not moved yet.
- **REX, the resolved EXIOBASE** (Cabernard & Pfister 2021): "Add a database" → REX, from Zenodo (a year from 2006 to
  2015, 4.1 to 4.9 GB) or a downloaded `Year_<year>_RMRIO.zip` or folder. 189 countries × 163 industries in million
  euro, with REX's nine indicators (climate, PM health, water stress, biodiversity loss, material, value added,
  workforce, blue water, land)
  and one method per indicator (family "REX"); climate also counts in the project's methods in kg CO2-eq. The table is
  too large to calculate like EXIOBASE, so the import computes every sector's footprint once and stores each sector
  with its main inputs (at least 1 % of a footprint) and the rest of its supply chain as one flow per indicator: every
  sector gives REX's footprint, and the supply chain stays visible. "Other database" finds the dataset's own country.
  **Water and land by origin country:** blue water and land are linked to a flow list of the project (ecoinvent's
  names, EF 3.1 through the mapping), and the rest of each sector's supply chain comes from processes by origin
  country (each country with at least 0.1 % of it; the others from "other countries", GLO). So methods with factors
  by location (AWARE, EF 3.1 water and land use, LC-IMPACT water, GLAM) value them where they arise: for REX 2015
  within 0.6 % (water) and 0.9 % (land) of the exact result by origin country, in the median over all sectors.
  Needs the package h5py (new dependency); the import of 2015 takes about 2.5 minutes and 3 GB of memory.
- **HESTIA's crops on BAFU 2026**: "Add a database → HESTIA" writes a prepared file of HESTIA's aggregated agri-food
  data (CC BY 4.0; the release of 2026-04-30: 684 datasets of crops and processed crops by country, with their inputs
  from BAFU 2026 and their emissions as EF 3.1 flows) into a project with BAFU 2026. Every link of the file is checked
  against the project before anything is written, and a project without BAFU 2026 is refused with the reason; a failed
  import removes what it wrote. The database counts as background data although it builds on BAFU 2026: read-only,
  found by the search (also with BAFU 2026 alone chosen), part of the automatic choice, with BAFU 2026 below it however
  it is chosen, and removable under Start. Its metadata carry HESTIA's licence and the citation the Registry of Open
  Data on AWS asks for; `lca_wrench.repair` puts them back with the database's mark. The prepared file is downloaded
  in the dialog from LCA Wrench's site data (a GitHub release, CC BY 4.0, 3 MB), checked against its size and
  checksum; a file of one's own can still be chosen.
- **HESTIA on another background**: "Other database" compares a HESTIA product by what HESTIA takes from BAFU 2026,
  and "Move to this background" moves HESTIA as it moves a model, for example onto ecoinvent once its BAFU inputs are
  reviewed there: the copy is background data on top of the target, with HESTIA's licence and citation; one undo
  removes it.
- **HESTIA linked to ecoinvent 3.13**: in a project with ecoinvent 3.13 cut-off, "Add a database → HESTIA" writes the
  2026-04-30 file onto it by a link table LCA Wrench ships (codes only, no ecoinvent data): each BAFU input to the
  ecoinvent dataset for the HESTIA dataset's country or region, emissions to ecoinvent's flows (670 of 730; the others,
  substances ecoinvent's flow list lacks, are left out and counted). On-farm water counts as ecoinvent counts water:
  60 % of the water taken evaporates, 40 % returns (an assumption, named in the dialog, the exchanges and the
  database's `changes`). No BAFU 2026 needed.
- **HESTIA in two variants**: "Add a database → HESTIA" downloads, next to the database with PEF rules
  (`hestia-2026-04-30`), one with the on-farm emissions as HESTIA reports them (`hestia-2026-04-30-original`): carbon
  gains from land-use change credited and N lost with eroded soil counted, which the PEF rules leave out. The same
  HESTIA cycles, BAFU 2026 links, allocation and pesticides otherwise; both can be in one project. The dialog and each
  database's metadata carry a caution (the original is not PEF-compliant) and a link to the script that made it.
  "Link to ecoinvent 3.13" works for both.
- **Models made elsewhere** (Activity Browser) are marked read-only, with "Copy as own model" (processes, exchanges,
  parameters and formulas).
- **Waste treatments** stored as in ecoinvent 3 (the waste as product, produced negative) are marked. Waste that
  arises is entered negative; adding one with a positive amount asks whether that is meant as a credit.
- **Start**: a diagram of how LCA Wrench is organized. With many databases and method files, the five used last
  first and the rest behind "Show all"; long method lists begin with "Recently used".
- **Phones and narrow windows**: no sideways scrolling, a compact header, choosing from a list goes down to the
  detail, no zoom when a field is tapped on an iPhone. Error messages stand out and say when the server is gone;
  deleting asks in the app's own dialog.
- **Linux installer**: `LCA-Wrench-Linux.tar.gz` with `install.sh` and `start.sh`, as on macOS: its own Python 3.12
  and checked packages inside the folder, no root password, a menu entry "LCA Wrench". Tested on Ubuntu 26.04 and
  22.04, Debian 12, Fedora 41 and Arch Linux (x86_64).
- **Tests on Linux, Windows and macOS**: the GitHub workflow installs the release packages as a user does, checks a
  known result, runs lint and all tests (browser tests in Chromium, on macOS also WebKit) and updates from the last
  release.

### Changed

- **Completed factors** apply only to method families that leave most sub-compartments without a factor of their own
  (the BAFU 2025 template, as before). Families that characterize sub-compartments themselves (ecoinvent's LCIA
  methods) are no longer completed, so their results match the method again.
- Start page: "New project" sits under the introduction, beside the current project; the box comparing the app with
  the Activity Browser is gone.
- Start page: "Add a database …" is one button, as large and green as "Apply" above it, instead of five small ones;
  the source (ecoinvent, BAFU 2026, a premise scenario, EXIOBASE or REX) is chosen in the dialog.
- Result: the tab "Supply chain" comes right after "Contributions", before "Map".
- Result: the button "Uncertainty" leads to the uncertainty and sensitivity analysis of a calculation setup with the
  product (the open one if it has it, else one to choose or a new one).
- **Tour**: 17 steps instead of 10. New: getting impact methods (the common methods, the open data for regionalized
  methods and the method editor), a process's place on the map, uncertainty and sensitivity (pointing at the
  uncertainty card of a setup), the result by location, all categories and single scores, the climate over time, and
  comparing (across projects, background databases and scenarios, with "Why different?", "Versions" and "Other
  database"). The databases step names the imports (BAFU 2026, ecoinvent, premise, EXIOBASE, REX).

### Fixes

- **Common methods on BAFU 2025** (found by name): water emitted to air in kg took the factor per m3 and counted 1000
  times (EF water use of the Swiss electricity mix 15.7 instead of 0.0157 m3 world eq.), and radionuclides in Bq took
  the factor per kBq. The units are now compared, ecoinvent's from its elementary flows 3.9 as bw2io ships them; water
  in kg and activity in Bq take a thousandth of the factor, natural gas in Nm3 that per Sm3 (as ecoinvent's table of
  version 2 to 3 flows does), other units that differ none (listed with the method). Natural gas, hard coal, mine gas,
  sand, clay and several water flows had no factor: BAFU's names are now also read without a unit or a region at the
  end ("Gas, natural/m3", "Water, RER") and five short names in ecoinvent 3's ("Coal, hard"). Cumulative energy demand
  of heat from natural gas: 1.25 MJ per MJ instead of 0.056. Methods written before keep the old factors until written
  again. GLAM's methods, which find BAFU 2025's flows the same way, can now reach 22 more of them (1559 of 2678).
- **Common methods on BAFU 2026**: the final repositories for radioactive waste (EF 3.1 under "land use", ecoinvent a
  resource) had no factor in Ecological Scarcity 2021 and EDIP 2003; the Swiss electricity mix now has 497 UBP/kWh
  instead of 270 (KBOB: 515).
- **Monte Carlo**: each resource group draws with its own seed, derived reproducibly from the run seed. Separate models
  are now independent; values both share (the background) stay common to them.
- **Uncertainty on BAFU 2026** stopped with "Real, positive scale (sigma) values are required for lognormal
  uncertainties": 2,833 of its values have a lognormal with σ 0, and stats_arrays refuses a whole matrix for one of
  them. A value whose distribution cannot be drawn (σ 0, also bounds the wrong way round and the like) now counts with
  its amount in every draw, in the uncertainty and the sensitivity analysis; a lognormal with σ 0 has no spread.
- **What drives the spread?** showed "? as input of ?" for every data value when the app had another project open
  as the analysis ended (comparing across projects, "Versions" and imports switch it for a while): the names were
  looked up in that project. They now come from the job's own project, like the numbers, which were not affected.
- **Windows**: deleting a project or a background database failed with "WinError 32" because the calculation cache
  kept its processed files open. The cleanup after a failed import or test copy left a half-deleted project behind, and
  a new one of the same name failed with "Project directory already exists". Files are now closed first, folders are
  removed with retries, and a folder left over by 0.1.0 no longer blocks a new copy. On Windows, opening a project also
  releases the files of the projects opened before, so the Activity Browser can delete or change them.
- **Imports**: premise and EXIOBASE imports no longer drop or delete models created while they run.
- **Changes from outside** (Activity Browser, a script): a database another program was still writing when LCA Wrench
  looked could stay half-read. Brightway writes it in steps (the list, the rows, the list again when processed), and
  a model written that way stayed a background database until LCA Wrench was restarted. The check now notes the
  files' state before it reads them, so the last step is seen at the next check (the page asks every 3 s); a list that
  cannot be read at that moment no longer counts as LCA Wrench's own write. A change another program made while a
  request ran was taken for LCA Wrench's own and never read (a model from the Activity Browser appeared only after
  a restart); it is now read at the next check too.
- **Working copies** keep the background choice of their original, and a copy that reuses the name of a deleted one
  is not served from that copy's cached results.
- **Amount set to 0** removes its uncertainty distribution (a lognormal kept sampling around the old amount); undo
  restores it.
- **Installers**: started from the source code (a clone or "Source code (zip)"), the macOS and Windows installers now
  say so and point to the release packages instead of failing with a misleading network error (#1).
- **`scripts/validate.py`** on Windows deletes its temporary project copy at the end (its own bw2calc objects kept
  the files open). It sends the header the stricter origin check (see Security) requires.
- **Windows installer**: no red "NativeCommandError" lines in `installation-log.txt` when a step writes to its error
  output.
- **EXIOBASE linked to EF 3.1 flows** (BAFU 2026's `ef-3.1-biosphere`): no emission was linked, as bw2io looks for
  ecoinvent's names ("Carbon dioxide, fossil"), so every EF method gave 0 for EXIOBASE. Now flows go through the flow
  mapping ecoinvent ↔ EF 3.1 (444 of 1,113, characterized by every EF 3.1 category). An EXIOBASE imported that way
  must be removed (Start) and imported again. PFC and HFC (in CO2-eq) now also count in methods that write the unit
  "kg CO2 eq" (EF 3.1), not in the parts biogenic and land use; a method naming a flow that no longer exists is left
  as it is, its matrix file too, instead of breaking the import. Flows without a counterpart keep EXIOBASE's unit (land in km² was scaled by
  10⁶ to m² while the flow said km²).
- **EXIOBASE from a file**: the dialog had only a path field, and its example looked like a value; with it empty,
  "Import" asked for a version and a year. Now "Choose file …" picks the IOT_….zip: a web page does not get a file's
  path, so it is copied into a temporary folder (with progress) and that copy is deleted after the import. A path
  can still be typed, also of the unpacked folder, and may keep its quotes; year and table come from the file name.
- **Other database**: a waste treatment stored with +1 (BAFU) and its counterpart stored with −1 (ecoinvent 3)
  counted as a credit on the other side; the amount now changes its sign. Direct emissions are matched in the flow
  list of the other database (in a project with BAFU and ecoinvent each flow found itself before, and an ecoinvent
  method valued it with 0), with the unit converted.
- **Single scores with factors by location**: each part of a single score is now its category's result. The single
  score characterized the inventory with the normal factors only, so with factors by location (EF 3.1's country
  factors from the JRC's workbook, a process's place on the map …) a part such as EF 3.1's water use differed from the
  water use result, and the single score with it.
- **A method changed by another program** (the Activity Browser, a script calling `bd.Method(...).write`) was
  calculated with its old factors until LCA Wrench was restarted, as the calculation keeps a method's factors and unit
  scores by its name. The check for changes from outside now compares each method's entry in `methods.json` and its
  files, and drops what is cached of a method that changed; the background matrix stays.

### Security

- Brightway bw2data 4.8 with deepdiff 8.6.2 (CVE-2025-58367, CVE-2026-33155). LCA Wrench did not use the affected code
  path (bw2data revisions), but the packages shipped the vulnerable version. Results are unchanged.
- The premise environment (future scenarios, `.premise-venv`) gets bw2data 4.8 and deepdiff 8.6.2 too: it still pinned
  bw2data 4.7, which brought deepdiff 7.0.1. An environment set up earlier is brought up to date at the start of the
  next scenario job.
- Stricter check that requests come from LCA Wrench itself: the full origin including the port must match, and
  changes need the app's own header.

### Other

- Faster background builds: production amounts are read in one vectorized step (results identical).
- Faster factorization of matrices with many columns without inputs (REX's processes by origin country): they are
  solved apart, exactly (REX 2015 with 4 million such inputs: 23 s instead of over 44 s).
- Documentation: validation results per platform, what the CI checks, a release checklist, and how to update.
- Documentation: [docs/validation.md](docs/validation.md) checks factors, normalization and weighting against their
  publications (IPCC AR6, RIVM's ReCiPe report, EPS 2020d, FOEN's Ecological Scarcity 2021, the JRC's EF 3.1 package)
  and results against the KBOB list of Swiss construction data; the defects it found are fixed (see Fixes). It also
  compares results with five published studies (IPCC AR5's electricity ranges, IEA PVPS rooftop PV, PSI's cars for
  FOEN, Agroscope and Poore & Nemecek for crops, Dai et al. for Li-ion batteries) and names data errors in five BAFU
  datasets: tunnel strawberries (18 to 126 kg of polyethylene incinerated per kg of strawberries) and Swiss heated
  tomatoes (2.7 kg of steel and 1.7 kg of polypropylene per kg of tomatoes).
- Development: ruff is pinned to 0.17.7 (`requirements-dev.txt`, `pyproject.toml`), so a new ruff release with new
  checks no longer fails the CI on unchanged code.

Download `LCA-Wrench-Mac.zip`, `LCA-Wrench-Windows.zip` or `LCA-Wrench-Linux.tar.gz` from the release page.
"Source code" is not the installer. To update from 0.1.0, close LCA Wrench and install the new package over the old
folder, as the package's `README.txt` describes.

## 0.1.0

First public release.

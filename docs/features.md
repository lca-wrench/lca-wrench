# Features

## Parameters and formulas

As in the Activity Browser, parameters are named values (number or formula), and amounts in your own models can have a
formula instead of a number (ƒ next to the amount in the data sheet). There are three scopes; the narrower one wins:
activity, then model, then project. They are stored in Brightway's tables (`ProjectParameter`, `DatabaseParameter`,
`ActivityParameter`, `ParameterizedExchange`, groups `model:code` as in bw2io and the Activity Browser); the formulas of
amounts are also stored in the exchange (`formula`, `original_amount`). The Activity Browser therefore sees the same
parameters.

Every change is first checked in memory (unknown names, syntax, cycles, result not a finite number); only then does
LCA Wrench write and recalculate. Only the project and your own models are recalculated, never parameters of the
background data. Renaming and deleting work only as long as no formula uses the name. Every step is in the history and can
be undone; a deleted activity comes back with its parameters. Excel export and import carry parameters and formulas.
Tested in `tests/test_params.py` and in the browser.

Limits: Monte Carlo does not sample uncertainty of parameters (only of the amounts themselves); dependencies between
activity groups (Brightway `Group.order`) are not managed.

## Excel: exchanging your own models

In "Model" (model chosen on the left): **Export Excel** downloads the model as `.xlsx` in the format of bw2io
(`write_lci_excel`), which the Activity Browser also understands via "Import, Excel". **Import Excel** reads such files as
a new model (bw2io `ExcelImporter`). If even one exchange finds no partner, nothing is imported; the message names the
first cases. If the model name already exists, the new model is called "… (Import)". The import appears in the undo
history.

**Linking.** bw2io writes only name, unit, location and category of the partner for each exchange. That is not unique
when a background activity was copied into the model (same name) or when an activity in ecoinvent has several products.
The export therefore also writes the partner's database (a column bw2io already knows) and reference product. The
import links such exchanges exactly: activities by name, reference product, unit, location and database; emissions by
name, unit, category and database. If a database has a different name in the target project, the reference product
still counts. Files without these columns (Activity Browser, older exports) are linked as before: activities by name,
unit, location (and categories), emissions by name, unit, category, references within the model by name. If an exchange
matches several datasets there, the import stops with a message naming these exchanges.

**Parameters.** Project, model and activity parameters and the formulas of the amounts are carried over (bw2io sections
"Project parameters", "Database parameters", "Parameters"). The import checks them in memory first; if they cannot be
calculated, nothing is created. The groups of the activity parameters are named after the new model (the file carries
the old name, which would conflict with the original in the same project). Project parameters that already exist keep
their value; the message names them. Undo removes the model and the project parameters it brought, unless something else
uses them.

Limits: only the bw2io layout (one sheet per database), at most 25 MB; comments of the activities are carried over,
uncertainty information of the exchanges is not checked. Tested in `tests/test_excel.py` (round trip of the example
model, random background activities as inputs, a background activity copied into the model next to the original,
activities with the same name and different products, files without the new columns, ambiguous and unlinkable files,
broken files, parameters and formulas, API) and in the browser.

## Why different? (working copy against original)

In a working copy with changes, the result shows the tab "Why different?": the difference between copy and original,
split onto the individual changed exchanges, as a list with contribution and share. The split is exact:

```text
h1 − h0 = − s0 · ΔA · x1  +  c0 · ΔB · x1        s0 = c0 B0 A0⁻¹ (unit scores of the original), x1 = scaling in the copy
```

Each changed exchange is an entry of ΔA (input) or ΔB (emission) and gives exactly one term. The other changes are already
contained in x1: a contribution therefore holds "with all other changes included". ΔA is read from the two matrices,
not from the typed amounts, because Brightway stores matrix values in float32. What the list does not explain (changes
outside the app) is shown as "Not explained". Tested in `tests/test_why.py` against two independent bw2calc calculations
(original and copy) and in the browser. Open: comparing two different products with a common origin is not implemented.

## Comparing versions (for example ecoinvent 3.10 against 3.11)

In the result of a background product, tab "Versions": choose the project and database of the other version (another
project or a second database in the same project), "Compare". LCA Wrench looks for the same product there (same code,
otherwise same name, product, location, unit) and splits the difference exactly (`lca_wrench/versions.py`):

```text
h1 − h0 = Σ_j (c0·ΔB_j − s0·ΔA_j)·x1_j  +  Σ_k Δc_k·g1_k  +  s0·(f1 − f0)
s0 = c0 B0 A0⁻¹ (unit scores of the old version), x1 = A1⁻¹ f1, g1 = B1 x1 (new version)
```

Both supply chains (everything the product reaches) are put on a common index; datasets are matched by their code
(ecoinvent keeps its UUIDs across versions), otherwise by name, reference product, location and unit; the databases of
the comparison count as the same, others (for example a shared biosphere) by their name. A dataset that only one
version has gets an empty placeholder in the other (produces itself, needs and emits nothing). Column j is a dataset: its
part is what its changed inputs, outputs and emissions cause, valued with the unit scores of the old version and used
as often as the new version uses it. New datasets carry their whole impact; removed ones show up at the datasets that
used them. Δc are changed characterization factors (flows by code, otherwise name, compartment, unit). Clicking a
dataset shows its individual changed exchanges (old, new, contribution).

Tested in `tests/test_versions.py`: version 2 as a copy of the test project with a changed amount, emission, removed
exchange, new dataset and changed factor; the parts are compared with two independent bw2calc calculations; matching by
code and by name; API. Limits: only background products (not your own models); Activity Browser 2 projects only as a
copy (see [data.md](data.md)).

## Other database (the same product with another background database)

In the result, tab "Other database": the same product, calculated once with the background data of this project (for
example BAFU 2026) and once with another background database (for example ecoinvent). The other database can be in
another project or in the same one ("Project with the other data"). Code: `lca_wrench/crosswalk.py`; interface:
`lca_wrench/static/js/views/crosswalk.js`.

What the product needs is fixed by the model and stays the same on both sides. With x the supply in this project:

```text
d = f_b − A_bf x_f      amount of each background product the model takes directly
g = B_f x_f             direct emissions of the model's own activities

h_A = s_A · d + c_A · g                                   (the normal result)
h_B = Σ_i d_i k_i s_B(m(i)) + Σ_f g_f c_B(m(f))
```

m maps each background dataset to its counterpart in the other database, and k converts its unit. For a product of the
background itself, d is just that product.

- **Datasets:** every background dataset the product uses directly gets a counterpart, in this order: (1) a choice the
  user made or loaded from a mapping file; (2) the same code in the other database (the same database twice, or versions
  that keep their codes); (3) the same name, reference product, location and unit (a premise scenario gives its
  datasets new codes), shown as "same name, location and unit" and counted as sure; (4) a suggestion from name,
  reference product, location and unit. The user confirms
  suggestions ("Confirm suggestion", "Confirm good suggestions (n)") or changes them ("Change", search in the other
  database). "No counterpart" counts as zero on the other side; the share of the result here that such datasets carry is
  shown, as is the share of unsure suggestions.
- **Units:** converted where both units measure the same thing (mass, energy, volume, freight, area, time …); otherwise
  the match is marked "Unit does not fit". A waste treatment stored with +1 (BAFU, ecoinvent 2: a disposal service)
  whose counterpart is stored with −1 (ecoinvent 3: the waste as product, see "Waste treatments: the sign") changes
  its sign there; before, it counted as a credit.
- **Scenarios and EXIOBASE on the other side:** the datasets there are scored on their own database when the
  calculation does not include it (a premise scenario or EXIOBASE is only part of it once chosen under Start).
- **EXIOBASE (proxy sectors):** an input-output table has no dataset of the same name. Each dataset gets the industry
  its activity belongs to, or that industry's product, in the region of its location (`lca_wrench/sectors.py`). Both
  tables work: industry by industry (163 industries) and product by product (200 products), recognised by their
  names. The industry, in this order:
  1. **ISIC** (ecoinvent): the dataset's ISIC rev.4 class through the sector matching of Peng & Pfister (2023),
     coarsened to 3 and 2 digits where a class is not listed;
  2. **name rules**: words of the name and reference product, with BAFU 2025's EcoSpold01 category and BAFU 2026's
     sector ("Electricity, hydropower, at power plant" → electricity by hydro, "Diesel, at regional storage" →
     petroleum refinery, "Transport, freight, lorry …" → other land transport). With ISIC candidates a rule only
     narrows them ("market for electricity, low voltage" → distribution and trade of electricity);
  3. **category or sector alone** (BAFU "chemicals" → the chemical industries), marked unsure;
  4. **words only**: the industries sharing most words with the name, marked unsure.

  Several candidates are ranked by the words they share with the dataset; among equals the "nec" industry comes first
  (ISIC 2011 → chemicals nec). In the product table each industry stands for its products, the one the name points to
  first ("Heavy fuel oil" → Heavy Fuel Oil, "Petrol" → Motor Gasoline), else its main product. Region: the region
  matching of Peng & Pfister (2023); a location covering several regions (GLO, RER, RoW) takes the one with the largest
  production of the sector. Checked on all datasets of BAFU 2025 (90 % by name rules, the rest by category), BAFU 2026
  (90 % by name rules) and ecoinvent 3.9.1 (by ISIC), and against the EXIOBASE 3.8.2 tables of 2022 (all 163
  industry and 200 product names recognised).

  The amount is converted into million euro with the price of the product: ecoinvent's property "price" (EUR 2005, not
  deflated to the table's year) or a price typed in under "Change" ("Use with this price"); without one, the sector is
  shown with "Price missing" and counts as zero. BAFU datasets have no price, so each needs one typed in. The tables are
  in `lca_wrench/data/sectors`.
- **Direct emissions** of the model's own activities, matched in the flow list the other database links to (its
  biosphere databases): same code, otherwise the same name and compartment after normalizing the spelling ("Carbon
  dioxide, fossil" in "emissions to air" = "Carbon Dioxide (fossil)" in "Emissions / Emissions to air"), the unit
  converted (kg here, g there); a flow whose unit does not convert counts as without counterpart.
- **Methods:** the same method, otherwise the same EF 3.x category (sentier's "Climate change-Biogenic" = ecoinvent's
  "climate change: biogenic"); otherwise chosen by hand ("Method there"). Methods with different units are not compared.
- **Saved and shared:** confirmed matches are kept in `lca-wrench.json` per pair of databases. "Export matches (JSON)"
  and "Load matches (JSON)" use randonneur JSON in the format of
  [sentier-mappings](https://github.com/sentier-dev/sentier-mappings): "replace" entries from a source code to a target
  `{database, code}`. Targets in ecoinvent are written by code only, never with name, amounts or flows, and marked
  `target_proprietary: true`, because ecoinvent is licensed. sentier-mappings has bridges from BAFU 2026 to the EF 3.1
  flows (used by sentier-brightway), but no bridge from BAFU to ecoinvent processes.
- **Largest differences:** the second view of the tab splits the difference exactly into one part per dataset,
  d_i (k_i s_B(m(i)) − s_A(i)), plus one for the direct emissions (a dataset without counterpart counts with minus its
  score here). Ranked by size, with each part's share of the difference, the running total and the ratio "there / here"
  per unit: these are the datasets the result is most sensitive to, so their matches are the ones to check first
  ("Check match" jumps to them). Parts can offset each other; their shares add up to 100 %.
- **Down the supply chain:** ▸ on a matched dataset splits its part again by its own inputs. Each input here is paired
  with an input of the counterpart there: a saved match, the same dataset or code, else the best name match among the
  counterpart's inputs (same scoring as the suggestions, unit must convert). From the technosphere column,
  s_c = Σ (−A_rc / A_cc) s_r + direct_c / A_cc, so the parts (pairs, inputs only here or only there, own emissions) add up
  to the pair's part. Every pair opens further, level by level.
- **Move the model there:** "Move model to this background …" relinks the model to the reviewed matches for good, as
  a copy (see "Moving a model to another background").
- **API:** `GET /api/crosswalk/targets`, `POST /api/crosswalk` (compare), `POST /api/crosswalk/trace` (one level down),
  `POST /api/crosswalk/search`, `POST /api/crosswalk/choose`, `POST /api/crosswalk/confirm`,
  `GET /api/crosswalk/export`, `POST /api/crosswalk/import`, `POST /api/crosswalk/move/plan`, `POST /api/crosswalk/move`.

Tested in `tests/test_crosswalk.py` (a model on the BAFU data of the test project, calculated against a small
ecoinvent-shaped database in another project): side A equals the normal result; side B equals a hand calculation from
the matched datasets, the unit conversion and the direct emissions; suggestions, the user's choice, "No counterpart"
and going back; export in the format of sentier-mappings (ecoinvent by code only) and loading it again; the same
database twice gives the same result; method and unit matching; API. The first calculation against another database
prepares it, which takes some time. `tests/test_backgrounds.py`: a premise-like scenario outside the calculation is
scored on its own data (also one level down); EXIOBASE proxy sectors by ISIC class and region, the price from the
dataset and typed in, and its export as a conversion factor; both tables (industries and products, with EXIOBASE's
names) for datasets with ISIC class (ecoinvent), with a category (BAFU 2025) and with a sector only (BAFU 2026).

## Several products and allocation

A process with several products (milk and meat from one farm, boards and chips from one sawmill) is stored as the
[Activity Browser 3](https://github.com/LCA-ActivityBrowser/activity-browser) stores it, with
[bw_functional](https://github.com/LCA-ActivityBrowser/bw-functional) (database backend `functional_sqlite`): the
process and each of its products are nodes of their own. A product names its process (`processor`), carries
properties per unit of product (mass, price …; with `normalize`, multiplied by the amount produced) and the share of
the process's inputs and emissions it bears (`allocation_factor`). The process says how the shares are found
(`allocation`): in equal parts, by a property all its products have, or by hand. Code: `lca_wrench/functional.py`,
the engine in `lca_wrench/engine.py` (`Foreground`).

- **Calculation:** every input, emission and credit of the process is split onto its products by their shares; each
  product's own production goes to its own column. This is what bw_functional does when it prepares the database for
  bw2calc, and the tests check that both give the same result. A process with one product stands for that product; a
  process with several asks which product to calculate. Shares that do not add up to 1 are calculated as given (as
  bw_functional does) and noted at the process.
- **Data sheet of the process:** the card "Products and allocation" lists the products with their amount (editable in
  own models), share and impact per unit, and the allocation in use. Changing it (in equal parts, by a property, by
  hand) recalculates at once and is a step in the history that can be undone. By hand, the shares typed in are scaled
  to add up to 100 %. When the allocation uses a property per unit (price), changing a product's amount moves the
  shares (revenue = price × amount).
- **Data sheet of a product:** the process's inputs and emissions, scaled by the product's share, and its result.
  The amounts are changed in the process ("Open activity").
- **Compare allocations:** every way the process can be split, side by side: the impact per unit of each product, with
  its share. Nothing is saved; only the models are recalculated with those shares, the background stays as it is.
  Choosing an allocation is a modelling choice, so the spread belongs in the result.
- **Own models only:** as everywhere, LCA Wrench changes only models made in it, or anything in a working copy.
  Databases made in the Activity Browser 3 are calculated live and changed only in a copy of the project.
- **bw_functional** is loaded without one part: when a project is opened, it brings the project's databases to its
  current data structure and writes a version mark into the project. LCA Wrench does not change projects without being
  asked, so this update runs only right before LCA Wrench itself writes into such a database.
- **Building such models in LCA Wrench:** there is no format to choose when a model is made. Every process of an own
  model has "+ Product" on its data sheet, with a note on what a co-product does. The first co-product in a classic
  model stores the whole model as the Activity Browser 3 stores it, in place: each process gets its product as a node
  of its own (name and unit of its reference product), and process ids, exchange ids, parameters and formulas,
  uncertainties, inputs from other models and calculation setups stay (inputs and setups now name the product). The
  allocation starts in equal parts. "Undo" stores the model in the classic format again. A model with a process that
  has several production exchanges, or one naming another dataset, is refused with a message. Afterwards the model
  needs bw_functional to be read, as in the Activity Browser 3.
- **Allocation only from two products:** the card "Products and allocation" appears once a process has a second
  product, with a note on ISO 14044: avoid allocation where possible, by splitting the process or by crediting the
  co-product for what it replaces (system expansion, LCA Wrench's credits); otherwise split by a physical relationship
  (mass, energy), only then by price; "Compare allocations" shows how much the choice moves the result.
- **Products and properties:** "+ Product" adds more products, each with its amount and unit, and × removes one again
  (not the last, and not while another process uses it). "+ Property" gives every product of the process a property
  (price, mass …, per unit of product, 1 until set); its values are typed into the table, and the allocation can then
  use it. A property the allocation uses cannot be removed. Every step can be undone; deleting a process deletes its
  products with it, and undo brings both back. (The API can also make a model in this format from the start:
  `several_products` in `POST /api/models/db`.)
- **Inputs:** a process of this format is an input only through one of its products: choosing a process with several
  products as input is refused, one with a single product stands for that product.
- **Copying:** a dataset of BAFU or ecoinvent copied into such a model becomes a process with one product (with all
  inputs and emissions); a process of such a model is copied with all its products, their properties and its
  allocation. A product copied into a classic model becomes one dataset with its share of the process (every input
  and emission times its allocation factor). LCA Wrench copies these itself: bw_functional 0.1.1's own copy of a
  process deletes the original's products.
- **Not yet:** storing a model back in the classic format other than by undo, Excel exchange and "Move to another
  region" for such models (both refuse with a message), system expansion in bw_functional's terms (LCA Wrench's
  credits remain the way to substitute), and the Circular Footprint Formula of PEF.

Tested in `tests/test_multifunctional.py`: a dairy farm (8 kg milk, 1 kg meat, 9 kg CO2 per run) and cheese made from
its milk, by hand calculation; the same farm written by bw_functional as the Activity Browser 3 writes it, with LCA
Wrench's results equal to bw2calc's on bw_functional's processing for allocation by price, by mass, by hand and after
a changed amount; the data sheets, undo and the comparison; the farm built step by step in LCA Wrench (new model,
process, second product, price property, allocation, inputs, removing and restoring a product, copies both ways,
deleting the process and undoing it), again equal to bw2calc; and a classic model with a parameter formula, an input
from another model and a calculation setup, stored in this format by its first co-product and back by undo, with the
same ids and formulas and results equal to bw2calc both ways.

## Search

Type English words; a location and a unit group narrow the result:

- **Location** as code or name ("CH", "Switzerland", "Schweiz", "Europe"), in the field or at the end of the search
  ("electricity low voltage germany"). Activities from the regions around it follow, nearest first: a country, then the
  European grids and regions (ENTSO-E, UCTE, RER …), then GLO and RoW. Each activity appears once, with the nearest
  location it has; a stand-in is marked "in place of CH".
- **Unit group** ("Energy (kWh, MJ)", "Mass", "Freight (tkm)" …), or the unit at the end of the search ("heat MJ"):
  energy leaves out power plants and grids, which are counted in units.
- **Order:** activities whose name holds all words come first (the words in a row at the start of the name before the
  rest, names with fewer other words before longer ones), BAFU's obsolete datasets ("xxx …") last; then the search
  engine's order. As in the Activity Browser 3, the words as typed count before the fuzzy hits.
- **Typos** ("steeel", "carbn dioxde") are corrected: the hits for the closest known word follow, marked as such.
- **Databases:** "All databases" means the models, the background databases of the calculation (Start, "Background data
  for calculating") and every input-output table (EXIOBASE), also when the calculation does not use it yet: its sectors
  in money repeat no process data, and a model has to find them to buy them (hybrid LCA). Other databases, for example
  a premise scenario not chosen, are searched by name in the database list.

The same search, with location and unit fields, picks inputs in a model and products in Calculate. Emissions and
resources are searched the same way, with a unit field (mass, volume, land use, radioactivity …) and a compartment field
(air, water, soil, resources; also as the last word: "nitrate soil"). Formulas and German names find the flows too:
"CO2", "PM2.5", "NOx", "SO2", "Lachgas", "Feinstaub"; flows without a sub-compartment come first.

## Moving a model to another region

In "Model", "Move to another region …" makes a copy of the model (or of all your models) whose background inputs come
from another country: "Electricity only" swaps the grid mix, "All inputs that exist there" every input that the data
have in a nearer location. Each input is looked up under the same name, product and unit; if the country has none, the
nearest region (DE → ENTSO-E/UCTE/RER → GLO). "Preview" lists every switch and the inputs without a counterpart, which
stay as they are. The copy is called "Model [DE]", its activities get the new location; the original stays. Models with
parameters cannot be moved yet. Suppliers are swapped by name only, not consumption mixes or imports.

## Moving a model to another background

A model built on ecoinvent 3.10 moved to 3.11 or 3.12, from BAFU to ecoinvent (or back), or onto a premise scenario:
in the result of one of its products, tab "Other database", compare with the other background database of this
project and review the matches, then "Move model to this background …". Code: `lca_wrench/relink.py`; it relinks with
exactly the counterparts the comparison shows (`crosswalk.counterpart`).

- **What moves:** every input from background data whose counterpart is sure or reviewed: the same dataset or code,
  the same name, product, location and unit, the user's choice (a suggestion counts once confirmed, ✓ or "Confirm
  good suggestions"), or a mapping file. The amount is multiplied by the unit factor (36 MJ → 10 kWh); into an
  input-output table in money (EXIOBASE) by the price, as in the comparison; a waste treatment stored the other way
  round changes its sign. The uncertainty distribution moves with the amount.
- **What stays**, with its old supplier, and is listed with the reason: suggestions nobody confirmed, inputs without
  a counterpart (or with "No counterpart" chosen), units that do not convert, a sector in money without price, a saved
  match whose dataset is gone.
- **Direct emissions:** when the target links to another flow list, each emission moves to its counterpart there
  (same code, else the same name and compartment, the unit converted); those without one stay and are listed.
- **Other models:** the models the model uses move with it (named in the preview), and their copies are linked to
  each other, as with "Move to another region"; through the API (`together: false`) only the model moves and inputs
  from other models stay linked to the originals.
- **A copy, not in place:** the move writes "Model [ecoinvent-3.12]" (with a number if that name is taken) and leaves
  the original as it is, as "Move to another region" does. The original is what the comparison and the check are
  computed from, a second move with more reviewed matches starts again from it, and models made elsewhere (Activity
  Browser), which LCA Wrench only reads, can be moved too. One undo step removes the copy, or all copies made together.
- **Preview and confirmation** in the app's own dialog: how many of the background datasets move, how many convert
  their unit or sign, how many come from the target already, how many stay, the emissions, the models moved with it,
  and the list of what stays. After the move the copy opens.
- **Check:** the copy is calculated on the target as the models are linked (nothing replaced by the chosen
  background) and its score split into what moved (inputs from the target, emissions in its flow list) and what
  stayed. What moved must equal what "Other database" gives for the same inputs (B, computed on the original); the
  copy's score then differs from B only by what stayed: here with its old supplier, there with an unconfirmed
  suggestion or zero. The result shows the copy's score, B, both parts and the list of what stayed with its share.
  If the calculation's background (Start) is one database that leaves the target out, the result says to choose the
  target there; until then the copy's inputs from it are calculated with their counterparts in the chosen one.
- **Not yet:** models with parameters or with several products per process (Activity Browser 3) are refused, as with
  "Move to another region"; so is a target that is not a background database of this project. A database compared in
  another project has to be added to this one first (Start → "Add a database").
- **API:** `POST /api/crosswalk/move/plan` (the preview) and `POST /api/crosswalk/move` (`model`, `target`, `project`,
  `together`, and the product `id`, `amount`, `method`, `target_method` for the check).

Tested in `tests/test_relink.py` with two small background databases with their own flow lists in the test project:
moves by code, by the same name, product, location and unit, by the user's choice (MJ → kWh), from a mapping file and
after confirming a suggestion; an unconfirmed suggestion and an input without counterpart stay; a waste treatment
changes its sign; emissions move to the other flow list (methane from kg to g), one without counterpart stays; the
models used move with it and are linked to each other's copies; the original is unchanged; the copy's score equals
bw2calc, what moved equals B's part for it and the rest of the difference is what stayed; with only the model moved,
the models it uses are named and the check is not applied to them; undo; the refusals; the API in German and English.
The browser test `test_04f` moves the example model.

## Models made elsewhere: read-only, and a copy

LCA Wrench changes only models made in it (or anything in a test copy of the project). A model made elsewhere, for
example in the Activity Browser, is calculated live but read-only, so nothing gets lost there. Model and data sheet say
so ("🔒 read-only") and offer two ways to change it: "Copy as own model" copies the whole model into a new own model,
"Name (copy)", with all processes and exchanges (also with several products per process, as the Activity Browser 3
stores them), the database's parameters, each process's parameters (in groups named as LCA Wrench names them) and the
exchange formulas. Inputs from the original's own processes come from the copy's; inputs from other databases stay. The
original is only read. The results of the copy are those of the original, and undo deletes the copy again. The other
way is a test copy of the whole project. "Copy into your model" on a data sheet still copies a single process.

## Waste treatments: the sign

ecoinvent 3 stores a waste treatment with the waste as its product, produced in a negative amount (−1 kg: it takes the
waste in). An input of such a treatment counts with its sign, in LCA Wrench as in Brightway and the Activity Browser:
**waste that arises is entered negative** (−0.2 kg), and the treatment adds its impact. Entered positive, it counts as
a credit, as if the treatment were avoided. BAFU's disposal services (ecoinvent 2 conventions) produce +1 kg and are
entered positive. LCA Wrench marks such treatments ("waste treatment") in the data sheet, in the search and when an input
is picked; picking one with a positive amount asks whether to enter it as waste (negative) or keep it as a credit, and a
positive amount in an own model is marked as a credit in the data sheet.

## Start: how LCA Wrench is organized

A diagram on Start shows the parts of a project and the views that work on them, with the icons of the bar on the left:
the project (Start) holds background data (Data) and your models (Model), each with its processes (inputs, emissions,
products; the processes of models also with parameters); the biosphere flows they emit or take; the impact methods with
a factor per flow and category (chosen at the top of the window); and the calculation setups, products × methods
(Calculate, then Result). Compare puts products from several projects side by side. Each view in the diagram opens on a
click.

## Start: the Brightway folder

Brightway keeps all projects of a user in one folder. Start shows which one, and **Choose another folder …** changes
it, for example to a folder on an external drive:

- **Other folders** lists the folders used before and Brightway's standard folder, with their number of projects.
- **Look for a folder** goes through the folders of this computer and its drives, or to a path typed in. A Brightway
  folder is the one that holds the file `projects.db` (usually named `Brightway3`); it is marked in the list.
- **Make a new Brightway folder here** makes an empty one for new projects: in the folder itself when it is empty,
  else as `Brightway3` in it.

LCA Wrench checks the folder first (its list of projects can be read, it can be written to, Brightway opens it), then
starts again by itself and loads the page anew, which takes a few seconds. It opens the project used last in that
folder and stays with the folder at the next starts. Not while an import, a download or a Monte Carlo run is under way.

Only the folder changes; nothing is copied or moved. To take existing projects to a drive, close LCA Wrench and the
Activity Browser, copy the **whole** folder `Brightway3` there (not single projects: they are listed in its
`projects.db`), then choose the copy. The two folders are independent from then on, even where projects have the same
name. What LCA Wrench keeps itself (own models' history, working copies, loaded method data) is in the Brightway folder
and goes along; the list in Compare is emptied when the folder changes, as it belongs to the projects of the other one.

A drive has to stay connected while LCA Wrench works on it. Before ejecting it, choose another folder or close LCA
Wrench. If the folder is not there, at the start or later, Start says so and offers to try again or to choose another
one; until then no project opens, and nothing is made in its place. Drives in the Windows format NTFS are read-only on
a Mac, and Brightway has to write even to read a project; exFAT works on both. On a slow drive (a hard
disk, the network) opening a project takes longer.

The choice is kept per user, outside the Brightway folders ([install.md](install.md#projects)); the Activity Browser and
other programs do not see it. Tested in `tests/test_folder.py` and in the browser.

## Start: the databases and methods used last

With many databases and methods, Start stays short. "Current project" lists the five databases used last, "Impact
methods" the five loaded files whose methods were used last; "Show all n" opens the rest. A database counts as used
when a data sheet of it is opened, a model in it is opened or chosen, the search is limited to it, a product of it is
calculated or it is chosen as background; a method when something is calculated with it or it is chosen. Never used
yet: the databases calculated with first, then your models, the biosphere last; files newest first. What was used is
kept in this browser, per project; nothing is written into the project.

Long method choices (more than eight methods, or more than twelve categories in one) begin with "Recently used", at the
top of the window and in the result. Another method keeps the kind of impact (climate change → climate change), else
its category used last. The methods have a card of their own on Start (open data, GLAM, tables by spatial unit, the
files loaded); an added database is removed by choosing it in one list. With several background databases, every
search hit names its database.

## Start: the guided tour

On the first visit a tour of 17 steps opens by itself; "Tour" at the top starts it again. Each step opens its view
and points at the part it explains, with an example where one is needed (a data sheet, a model activity, a
calculation setup, a result): project and impact method; the seven views; databases by role and the imports (BAFU
2026, ecoinvent, premise, EXIOBASE, REX); impact methods (the common methods, open data for regionalized methods with
their resolution 🌐 🏳 🗺, the method editor); data sheets; modelling calculated live; undo; a place on the map;
calculation setups; uncertainty and sensitivity; one result in detail; the result by location and its map with hot
spots; all categories and single scores; the climate over time; comparing; where help stays. A step whose part is not there yet (no setup,
nothing to undo) shows its text in the middle. The tour is in the interface language; that it was seen is kept in
this browser.

## Result: another impact category, scientific notation

The head of the result has the method and the impact category next to the amount: choosing another one calculates the
product again with it, on every tab (the choice at the top of the window does the same). Results are shown in
scientific notation with three significant digits, as a spreadsheet writes them: 1.23E-04 is 1.23 × 10⁻⁴, and zero
stays 0. This holds for scores and contributions, the map, all categories, single scores, climate over time, Sankey and
tree, inventory amounts and factors, "Why different?", versions and other databases, the result in the data sheet, the
table of a calculation, the comparison and the Monte Carlo statistics. Counts, shares, weights, prices and the amount of
the product stay as they are; the Excel and CSV exports keep every digit.

## Result: supply chain tree, a step down

The tab "Supply chain" (right after "Contributions") shows the product's supply chain as a tree: each path is a branch
of its own, hidden below the chosen share and cut at the chosen depth. A click on a process lets the tree start there:
the process with its amount on that branch, so its total is exactly the part it had in the product's tree, calculated
in the product's own system. The shares and the cutoff then refer to that process, and the line above the tree gives
its share of the whole result. So one goes down the supply chain step by step, as deep as needed; the path above the
tree leads back to any step, up to the product. A › at the edge of a box marks a process whose own inputs are not
shown yet. A click on the product itself, or on a process without inputs, only selects it: below the tree it shows the
amount, the impact with and without its supply chain, its data sheet, and "As new result" for the full analysis of
one unit of it. A change to the model, the amount or the product starts the tree at the product again.

## Sankey definition

A bar in the Sankey shows either the sum up to that activity (everything that passes through it, with its whole supply
chain) or, with "Own contribution", only the activity's direct emissions, which over all activities add up to the
result. Each activity appears once. This differs by definition from the Activity Browser's Sankey, where a box shows
the largest single path to the activity. See [../COMPARISON.md](../COMPARISON.md).

## Language

The interface is in English by default. "Deutsch" at the top right switches the whole interface to German ("English"
switches back); the choice is remembered in the browser. `LCA_WRENCH_LANG=de` makes German the default of the local
process. German is the source: the German text is the key, and the English translations are in `lca_wrench/i18n.py`
(server messages) and `lca_wrench/static/js/i18n.js` (interface); see [../CONTRIBUTING.md](../CONTRIBUTING.md). The
interface sends the language with every request (`X-Lang`). Stored texts such as the history are translated when read;
older entries stay German. Terms as in the Activity Browser: activity, exchange, reference flow, calculation setup,
working copy. Data (names of activities, methods, the example model) is not translated. The page loads its files under
`/ui/<version>/` (an identifier from modification time and size of all files), and the page itself is never cached, so
after an update the browser does not mix old and new JavaScript modules.

## Flows without a characterization factor

In Result, Inventory, each inventory flow shows whether the selected method has a factor for it: characterized,
characterized (flow mapping), characterized (completed) or not characterized. A filter shows only the not characterized
flows, ranked first those whose name has a factor in another sub-compartment of the same compartment, together with an
estimate (amount × that factor), clearly labelled as an estimate. A notice above the result gives the counts. The same
columns are in the Excel and CSV export. Details: [completed-factors.md](completed-factors.md).

## Completed factors

Some method implementations (the Ecological Scarcity 2021 methods of the Brightway template BAFU-2025-v2) carry most
factors only on the flow without sub-compartment. LCA Wrench completes them at calculation time: a flow without a factor
takes the factor of the flow with the same name, the same top-level compartment, no sub-compartment and the same
unit. Existing factors, including explicit zeros, are never overwritten; long-term sub-compartments and the methods
written from tables by spatial unit are never completed;
stored methods are not modified. The completion is on by default, visibly marked in the result, and can be switched off.
The list of added factors is shown and can be exported. Details: [completed-factors.md](completed-factors.md).

## Single scores

Result, Single score sums up the impact categories of a method family in one number, with the weighted share of each
category (bars and a table with result, normalization, weight and score; a click on a category shows its
contributions). The sets the project's methods allow are listed; a set names the categories the project lacks.

- **EF 3.1, normalized and weighted** (mPt): each of the 16 categories divided by its normalization factor (global, per
  person and year) times its weight in %, × 1000. Works with sentier's EF 3.1 (BAFU 2026), ecoinvent's "EF v3.1" with
  and without long-term emissions, and "EF v3.1 PEF".
- **ReCiPe 2016 endpoint, points** (Pt; 1000 Pt = the yearly impact of one person): human health, ecosystem quality
  and natural resources, each divided by RIVM's normalization (world 2010, per person) and weighted with a set of the
  Eco-indicator 99 panel: by default I/I for the Individualist, H/A for the Hierarchist and E/E for the Egalitarian
  perspective, as in SimaPro; H/H and the others can be chosen. Where a family has categories, the parts are the
  categories, and a note appears if they do not add up to the area's total.
- **Ecological Scarcity 2021, total UBP**: the eco-factors already weight, so the single score is the total: the
  family's total method (ecoinvent's "total", LCA Wrench's derived total for the BAFU 2025 template), else the sum of
  the categories.

- **EPS 2020d, monetized total** (ecoinvent's unit, euro of environmental damage): its factors already value the
  damage in money, so the single score is the family's "total" method, else the sum of its categories.

In the method choice at the top and in the dialog of a calculation setup, the families with a single score form a
section of their own, "With a single score", between the standard and the regionalized methods (a regionalized family
stays with the regionalized ones).

All numbers come from one supply of the product, characterized with each method (including flow mapping, completed
factors and factors by location), so they are the same as calculating each method on its own. The factors, their
sources and the points to check (mineral resources dominate RIVM's resource normalization) are in
[../lca_wrench/data/nw/README.md](../lca_wrench/data/nw/README.md).

A set whose methods are implemented on another list of elementary flows than the product's (sentier's EF 3.1 or the
PEF methods on an ecoinvent product) gets 0 for the categories the flow mapping does not fill: particulate matter,
toxicity, water use and resources (see [flow-mapping.md](flow-mapping.md)). Its single score would be too low, so the
list marks such a set "incomplete for this product" and picks a complete one by default; chosen anyway, the result
warns and marks the categories "not characterized".

A family the project lacks (BAFU 2026 brings only EF 3.1) is written into it from Start → Impact methods → "Common
methods (ReCiPe, UBP, EPS …) …": ecoinvent's implementation as bw2io ships it, carried onto the project's flow lists
([flow-mapping.md](flow-mapping.md#common-methods-written-into-a-project)).

API: `GET /api/singlescore/sets` (with `?id=<product>`: a `coverage` per set: native, mapped or missing),
`POST /api/singlescore` with `{"id", "amount", "set", "weighting"}`.

## Climate over time (dynamic characterization)

A static climate result adds up every greenhouse gas as if it were emitted at once and weighs it with a fixed factor
(GWP100). Result → **Climate over time** keeps each emission in its year and characterizes it with the IPCC AR6
functions of the package [dynamic_characterization](https://github.com/brightway-lca/dynamic_characterization)
(radiative forcing of a pulse of each gas in every year after it), following Levasseur et al. 2010
([doi 10.1021/es9030003](https://doi.org/10.1021/es9030003)).

**Timing.** In an own model, the data sheet has a column "Timing" for inputs and emissions: a **delay** (whole years
after the process) and a **duration** (the amount spread evenly over that many years from the delay on), 0 to 500
years each. Examples: the electricity of a use phase "years 0–19" (duration 20), the end of life "after 50 years"
(delay 50), a leak "years 10–14". The reference flow has no timing of its own: it is the process. Each change is a step
that can be undone; the timing is stored with the exchange (`"timing": {"delay": 50, "spread": 0}`) and is kept in the
Excel export and import (columns "timing delay" and "timing spread"). Timings chain: a process bought 50 years after
the product, with an input 2 years after itself, has that input in year 52; a loop with a delay is followed until it
dies out (at most 1000 years). Background data have no timing: a background product counts with the greenhouse gases
of its whole supply chain in the year it is bought.

**The tab** (there when the project has a climate method in kg CO2-eq) asks for such a method (the static reference,
by default the one of the result), a time horizon (1–500 years, default 100), a start year (the year of purchase,
default this year) and the kind of horizon:

- **fixed end year**: every emission counts up to start year + horizon, so later emissions act for a shorter time and
  count less; emissions after the end year do not count;
- **per emission**: every emission counts its own horizon years, as the static GWP does.

It shows the static result and both dynamic GWPs with their difference to the static one; the emissions per year
(with the static method's factors, by gas: CO₂, CH₄, N₂O, other gases), the radiative forcing per year (W/m², the
mean over the year and the Earth's surface) and the cumulative forcing (W·a/m²), whose last value divided by the AGWP
of 1 kg CO₂ is the dynamic GWP; and a table by gas with amount, static result, AR6 GWP per emission and the dynamic
GWP up to the end year. Without any timing everything happens in the start year: then the GWP per emission is the AR6
GWP of the inventory, which can differ from the method's own factors: another IPCC report, CO₂ to the stratosphere,
carbon monoxide, and the yearly steps of dynamic_characterization, whose GWP100 is 28.0 for fossil methane and 267 for
N₂O against 29.8 and 273 in AR6's table (BAFU 2026 electricity: 0.6 % below IPCC 2021 GWP100).

**Which flows.** Only flows with a factor in the chosen method count (also through flow mapping and completed
factors). They are matched to AR6 by CAS number and name, as dynamic_characterization does, with additions for the
names of BAFU and EF 3.1: halocarbons by their acronym ("Ethane, pentafluoro-, HFC-125" is HFC-125, not ethane),
"Nitrogen fluoride", "Carbon dioxide, land transformation" as CO₂, carbon dioxide taken from the air (a resource in EF
3.1, factor −1) as CO₂ uptake, methane and carbon monoxide by the origin in their name (biogenic or non-fossil; fossil
or land use as fossil). Methane without an origin counts as fossil, with a note. Flows that AR6 has no function for
(e.g. perfluorocyclopropane in BAFU 2025) are listed with their share of the static result and left out of the dynamic
one.

Not yet: timing in background data (bw_timex), biogenic carbon over time (e.g. Barbosa Watanabe & Cherubini 2026,
[doi 10.1021/acs.est.5c12391](https://doi.org/10.1021/acs.est.5c12391)) and prospective radiative efficiencies
(dynamic_characterization's `prospective` module). How it is calculated: [calculation.md](calculation.md#climate-over-time).

API: `POST /api/models/exchange/timing` with `{"exchange", "delay", "spread"}`; `POST /api/climate-time` with
`{"id", "amount", "method", "horizon", "fixed", "start_year"}`.

## Editing impact methods

The methods of a project (EF 3.1, Ecological Scarcity, IPCC, GLAM …) stay as they are. "Factors of the method" in the
head of the result, or the button under Start → Impact methods, opens the factors of the method chosen at the top of
the window: flow, compartment, unit, location and factor, filterable by flow, compartment, location or database, with
the result of the product open in Result. A method of the project is read-only there and offers **Copy to edit**; the
copy is an own method, changed in the same view. Code: `lca_wrench/method_editor.py`, interface
`lca_wrench/static/js/views/methode.js`, API `/api/methods/…`.

- **The copy** has every row of the original, also rows with a location `(flow, factor, location)` and rows by spatial
  unit, its unit, its description, its link to a table by spatial unit and the caution of its source. The origin is
  kept in the method's metadata, `lca_wrench_own: {"from": [original name], "created": time}`; only methods with this
  mark are changed, the API refuses the others (409). **Name:** the family "Own methods" (German "Eigene Methoden",
  in the language of the interface when the copy is made), then the original's category and indicator (without
  ecoinvent's namespace); "(copy 2)", "(copy 3)" … when that name exists. Own methods form a section of their own in
  every method selection, and Start lists them.
- **Calculated as the original:** the completed factors of a copy follow the method it was copied from (its family
  decides; a copy of the UBP total adds what the categories get), the flow mapping goes by the kind of impact in its
  name, and the factors by location come from its rows, its table by spatial unit and a loaded JRC workbook as for
  the original. A fresh copy therefore gives the original's result. Own methods never count in another family's
  completion or in the UBP total, so editing one changes no other method's result.
- **Changes**, each one step of the history:
  - a factor, typed into the list; several rows of the same flow and location become one, and an uncertainty
    distribution of that factor is replaced by the number;
  - "+ Biosphere flow": the flow search with its unit and compartment fields, and the factor (a flow the method has
    already gets the new factor);
  - × on a flow: the flow with its factors by location (and, in a copy of a method by spatial unit, its factors by
    unit);
  - "+ Location" on a flow: a factor for a country or region, as a code or a name ("CH", "Switzerland"); it applies
    to the activities there by the rules of factors by location below. × removes it;
  - "Name and unit …": family, category, indicator and the unit label;
  - "Delete method". A method keeps at least one factor.
- **Calculation setups follow:** renaming renames the method in every setup that uses it; deleting drops it from
  them, and the message names them. Undo brings both back, in their place.
- **Undo** writes the method back as it was before the step, after checking that it is still as LCA Wrench left it
  (a fingerprint of its rows and unit); changed by another program, the history is cleared instead, as for models.
  The method as it was is kept in `lca-wrench-undo/` next to `lca-wrench.json` while the step is in the history.
- **Import and export:** CSV (semicolon, UTF-8) or Excel with the columns `database, code, name, categories, unit,
  location, amount`: those of bw2io's LCIA Excel format (`name`, `categories` joined by `::`, `amount`; bw2io's
  `ExcelLCIAImporter` reads the Excel export) and the flow's database and code. A flow is found by database and code,
  else by name and compartment (and unit, where several match); `factor`, `compartment` and `flow` are understood as
  column names, "/" between compartments and a decimal comma too. An empty location is the normal factor; a spatial
  unit is written as JSON (`["watershed", 1234]`). "Import replaces all factors" makes the file's lines the method's
  rows (export and import give the same rows again, uncertainty included); "Import only changes and adds" sets the
  factors of its lines and keeps the others. Lines that match no flow, several flows or have no number are listed
  with their line number; if no line matches, nothing changes. One undo step.
- **Results at once:** a change drops only what the calculation keeps of this method (its factors in each cached
  calculation, its flow mapping, completed factors and factors by location); the background is not prepared again.
  The first result with a new factor by location takes a moment while the weights of the regions are prepared.

Not yet: methods made from scratch (only copies), editing the uncertainty of a factor, and adding factors by spatial
unit in the list (they come with a copy and can be changed or removed there, or imported). Tested in
`tests/test_method_editor.py`: the copy keeps every row and its metadata; it gives the original's result with
completed factors; a changed factor changes the score by exactly the change times the flow's inventory, equal to
bw2calc on the changed method; adding and removing a flow, against bw2calc; a factor for CH given to the Swiss
activities by regional.py and not to the German ones; renaming and deleting with a calculation setup; undo of every
step, and refused after a change elsewhere; CSV and Excel round trips, a file in bw2io's layout, lines that match
nothing; the API refuses methods that are not own. In the browser (`tests/test_browser.py`): copy, change a factor,
the result and the cross-check with bw2calc follow, undo, delete.

## Factors by location (regionalized impact assessment)

A characterization factor can depend on where the emitting activity is: EF 3.1 water use has a factor per country
(Switzerland 1.34, Spain 77.7 m³ world eq. per m³). LCA Wrench reads such factors from the method itself, in Brightway's
convention (rows `(flow, factor, location)`, which bw2calc leaves out) or as country copies of a flow (a flow with a
location of its own, "Water, AT", whose generic flow is in the same method). Each activity gets the factor of its
location; a part of a country (CA-QC) the country's; a region (RER, ENTSO-E …) the average of its countries, weighted
by the production volumes of the same datasets there, else by the output of the dataset's industry in the project's
EXIOBASE, else equally; GLO, RoW and unknown
locations keep the normal factor. Nothing is bundled and the stored methods are not changed. On by default, can be
switched off above the result; a method without such factors gives exactly the result it gave before. The country
factors of the JRC's EF 3.1 workbook (water use, land use, acidification, terrestrial eutrophication) are loaded once
from your own copy and apply to the matching EF 3.1 methods in all projects.

**Spatial units finer than a country** (watersheds, ecoregions, marine ecoregions, fishing areas): a method can give
factors for them in bw2regional's rows `(flow, factor, (geocollection, id))`. They work with the universal
regionalization layer of Sonderegger, Pfister and Oberschelp (Mendeley Data, CC BY 4.0), loaded once from your own
copy: a model process with coordinates (set on a map of the layer from its data sheet or in the form of a new process, by a click or by a place or postcode searched at OpenStreetMap once allowed; the dialog names the unit and its ids, and the address; copies of the process and the Excel round trip keep the point) gets
the factor of the unit at its point, any other place the area-weighted mean over its country's units. A switch
chooses the unit or the location code for processes with coordinates. Tables of factors per unit, watershed or
ecoregion are loaded from a file: the PM health impacts of Oberschelp et al. (2020) for every unit of the layer
(PM2.5, SO2, NOx, NH3 by emission height; one method per effect model), AWARE 1.2 per watershed (a method of its own,
"AWARE 1.2 · Water scarcity", on the flows of the project's EF 3.1 water use or, without one, on the water flows by
name and compartment, withdrawals minus releases to freshwater; and on the EF 3.1 water use methods), the land use factors of Scherer et al. (2023) per ecoregion (the land use model of GLAM;
four methods), or a table of your own keyed by BAS34S_ID or eco_code.

**Open data for regionalized assessment**: Start → Impact methods → Download open data … downloads the data on request
from where they are published (Zenodo, Mendeley Data, GitHub, WULCA), one by one or all missing ones in turn
(**Download and load all missing**, the layer first), each file checked against its size and checksum, and loads it:
the regionalization layer, PM per unit, land use per ecoregion (Scherer et al. 1.0.1), GLAM's public workbooks of all
impact categories with elementary flows (by country where GLAM regionalizes), LC-IMPACT 1.3 and AWARE 2.0 per unit of
the layer (the LCA Wrench site data: 17 methods with their own country factors, LC-IMPACT's toxicity by
sub-continental zone; [regional-factors.md](regional-factors.md)) and AWARE 1.2 per watershed from WULCA's own server
(its page names no licence; LCA Wrench fetches it there and does not redistribute it). The JRC's EF 3.1 workbook and
GLAM's researcher workbooks are listed with a link. The methods written from these data (tables by spatial unit, GLAM)
form a section of their own, "Regionalized methods", in every method selection. A symbol at each method shows the
spatial resolution of its factors: 🌐 global, 🏳 by country (rows with a location, country copies of flows, the JRC's
workbook), 🗺 by spatial unit of the regionalization layer (watershed, ecoregion, unit; with the source's native
resolution for LC-IMPACT and AWARE 2.0); the result shows it as a chip (`regional.resolution`,
`POST /api/methods/resolution`). Per impact category:
[regional-data.md](regional-data.md).

**GLAM by freshwater type and by country**: Start → Impact methods reads GLAM's workbooks (UNEP Life Cycle Initiative,
beta) of every impact category into methods of the project, with GLAM's factors by country where it has them; with
GLAM's researcher workbooks of toxicity, metal ions get factors for three
kinds of receiving freshwater (neutral, alkaline, acidic), and a model process gets the factor of the type chosen in
its data sheet, else GLAM's average. GLAM's and Scherer et al.'s methods reach BAFU 2025's flows too (codes of their
own) by the names of the flow mapping's ecoinvent flows, GLAM's also by CAS number, land use also by the flow's name.

**Map of the result**: Result, Map colours each country by the impact of the activities there (as "by location"):
its own activities, a part of the country's and the points in it; a region is spread over its countries with the
weights that also average its factors (production volume, EXIOBASE output, GDP or equal), or listed apart; global and
rest of the world have no country and stand in the list. Model processes with coordinates are points. The countries'
shapes come from the regionalization layer; without it the tab shows the list and offers the layer. Code:
`analysis.on_map`, `POST /api/map`.

The countries are drawn without borders, so the colours carry the map. To find the hot spots, the colour scale is
tuned above the map, and the choice is kept in the browser (`static/js/mapscale.js`):

- **Colour scale**: *logarithmic* (default): each power of ten below the largest country is one step, so small
  contributions show too; its **range** (1 to 8 powers of ten, default 4) sets how far down the colours reach, and
  anything smaller gets the lightest step: fewer powers of ten bring out the largest countries. *Linear*: in
  proportion to the largest country, only the large ones stand out. *By rank*: five steps with as many countries
  each, whatever their values, in the legend with the values where each step starts.
- **Highlight**: from 0.1, 0.5, 1, 2, 5, 10 or 20 % of the product's impact; countries below stay grey and points below
  fade. The line under the map counts the countries highlighted and their share together ("12 countries from 1 % of
  the impact, together 71 % of it"), and a highlighted country too small to see at this scale (Switzerland,
  Singapore …) gets a ring.

Credits are coloured in blue on the same scale. The legend gives the values at both ends of the scale, in the unit of
the method.

**Result by location**: Result, Contributions, "by location" lists the impact by the location of the activities that
cause it, with what the factors by location change there and how each factor was found; also in the export. Details:
[regional-factors.md](regional-factors.md).

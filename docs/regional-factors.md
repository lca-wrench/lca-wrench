# Factors by location (regionalized impact assessment)

Some impacts depend on where an emission or a resource use happens. A cubic metre of water taken in Spain deprives
other users more than one taken in Switzerland (EF 3.1 water use, AWARE: 77.7 against 1.34 m³ world eq. per m³), and a
kilogram of ammonia acidifies differently in each European country. A method with such factors gives each activity the
factor of its own location. LCA Wrench applies them in its engine; plain bw2calc uses only the global factors of a
method. Code: `lca_wrench/regional.py`, region lists in `lca_wrench/regions.py`, spatial units in
`lca_wrench/spatial.py`, tables by spatial unit in `lca_wrench/unit_tables.py`, LC-IMPACT 1.3 and AWARE 2.0 per
unit in `lca_wrench/layer_methods.py`, GLAM in `lca_wrench/glam.py`.

## Where the factors come from

Nothing is bundled; the data each impact category needs, where to get it and which of it the app downloads on
request are listed in [regional-data.md](regional-data.md). LCA Wrench reads the factors the method itself carries, in
two forms, and a file you load can add
more (3.):

1. **Rows with a location**, Brightway's own convention: a method row `(flow, factor, location)`, for example
   `(water_flow, 1.34, "CH")`. bw2data stores such rows; bw2calc filters them out and keeps the rows of the global
   location `GLO` (`consistent_global_index`), and bw2regional uses the others. The same format as bw2regional,
   so a method written for one works in the other.
2. **Country copies of a flow**: a flow with a `location` of its own whose generic flow has a factor in the same method,
   matched by code (`<code of the generic flow>_<location>`) or by name (`<name of the generic flow>, <location>`),
   with the same compartment and unit. Projects prepared for the EF 3.1 PEF method carry the JRC country factors of water
   use this way (flows "Water, AT", "Ground Water, CH", …). LCA Wrench turns them into a table (generic flow, country) →
   factor, so the generic water flows of every dataset get the factor of the dataset's country, also in data that never
   used the copies. A flow counts as a copy only if it has a location of its own: the BAFU 2025 flow list names water
   flows by country ("Water, unspecified natural origin, IE") without a location field, and they stay as they are.

3. **The JRC's EF 3.1 workbook**, loaded once from your own copy (see below).

A row with a location wins over a country copy for the same flow and place, and both win over a loaded file, which
only adds the places the method has no factor for.

4. **Rows with a spatial unit**, bw2regional's form `(flow, factor, (geocollection, id))`: a watershed, an ecoregion,
   a marine ecoregion, a fishing area or a unit of the universal regionalization layer (next section). They need that
   layer. A geocollection LCA Wrench does not know is skipped (the count is in the method's summary).
5. **Rows with a class**, `(flow, factor, ("freshwater", "acidic"))`: a factor for processes given that class. GLAM's
   toxicity factors for metals by freshwater type are written this way (see GLAM below).

## Loading the EF 3.1 country factors of the JRC

The JRC publishes the EF 3.1 characterization factors as an Excel workbook, `EF-LCIAMethod_CF(EF-v3.1).xlsx`, in the
EF reference package 3.1 (EPLCA, European Platform on LCA). Its sheet `lciamethods_CF` has a factor per location for
four categories: water use (AWARE, 209 countries), land use (212 locations), acidification and terrestrial
eutrophication (36 European countries); a blank location is the default. Brightway implementations of EF 3.1 carry only
the defaults. The JRC pages do not state whether the package may be redistributed, so LCA Wrench bundles none of it.

In Result, for a method on water, land use, acidification or eutrophication, **Load country factors from the EF 3.1
file …** reads your copy (about half a minute). LCA Wrench keeps only the flows whose factor differs between locations,
in a file next to `lca-wrench.json` on this computer (`lca-wrench-regional/ef3.1.json.gz`), never in a project, and
they apply in every project. Loading a file of the same version again replaces it; **remove** next to the file's name
takes it out. Code: `lca_wrench/factor_files.py`.

A loaded table applies to a method in one of two ways:

- **By flow.** The table's flows are found by their UUID (the code of the EF 3.1 flow list, as in sentier's BAFU 2026
  and EF 3.1 PEF projects) and, through the flow mapping ([flow-mapping.md](flow-mapping.md)), as the ecoinvent flows
  (biosphere3) matched to them. The table applies when the method's factors on those flows equal the table's defaults
  (relative tolerance 1e-3, at least 90 % of the shared flows); they get the table's factors by location. That picks
  the category the table was made for and leaves every other method alone. ecoinvent's EF 3.1 acidification,
  terrestrial eutrophication and land use match this way.
- **By ratio.** Where no flow is shared, a table whose factors are the default times one ratio per location, the same
  for all its flows, fits a method of the same kind of impact whose factors are all plus or minus the table's default.
  Each of the method's flows then gets its factor times the location's ratio. EF 3.1 water use is such a table (the
  country's AWARE factor over the world's 42.95, withdrawals positive and releases negative alike), and ecoinvent's EF
  3.1 water use such a method: it counts consumption as water evaporated to air, which the mapping does not connect
  to the JRC's withdrawals and releases. The kind of impact must be named the same (water use with water use), never
  "other".

A method that fits neither keeps its normal factors; the result then says that the loaded file does not fit it.
Projects that carry country copies of the water flows for only the countries their data use get the other countries
from the file, so region averages no longer count missing countries with the default.

## Factors by spatial unit: the universal regionalization layer

Many factors are given for areas finer than a country: AWARE and water stress by watershed, land use by ecoregion,
marine eutrophication by marine ecoregion, fisheries by FAO area. The "Layer for regionalized LCA data (LCI) and
characterization factors (LCIA)" of Sonderegger, Pfister and Oberschelp (2020, Mendeley Data,
doi 10.17632/8zxc3kzwxj.2, CC BY 4.0) intersects these maps: countries (Natural Earth admin 0 subunits), WWF
terrestrial ecoregions, Natural Earth urban areas, the WaterGAP watersheds of AWARE (`BAS34S_ID`), WWF marine
ecoregions and FAO fishing areas. Each of its 50,626 units lies in one country, one ecoregion, one watershed and so on.

**Loading.** About 100 MB, so not bundled. Above the result of a method with factors by spatial unit, **Load layer …**
takes the two files of the dataset at once: "Regionalization shapefile.zip" and "Description shapefile layer.xlsx"
(or the whole dataset as one zip). LCA Wrench reads the shapefile itself (no GIS library) and keeps a compact index
next to `lca-wrench.json` (`lca-wrench-regional/layer/`), for all projects. Reading takes about half a minute.

- **Ids.** A unit's country comes from Natural Earth's codes in the description (ADM0_A3 and GU_A3 to ISO alpha-2,
  `spatial.iso2`; geounits with a code of their own such as French Guiana and Svalbard keep it; Crimea reads UA). Its
  ecoregion is joined by the WWF object id (`OBJECTID_1`): the shapefile's `FID_terrec` gives another ecoregion than
  the WWF id for about one unit in eight. "No feature" is written as 0 in most id columns, although 0 is also a
  feature id (Indonesia): a unit counts as in a country only where it has a Natural Earth id. At sea, a polygon
  repeats for each FAO level that covers it (27, 27.4, 27.4.a): a point there has the ids of all of them, finest
  first, and the area counts once.
- **Areas** are the polygons' areas on the sphere (R = 6371.0088 km): Switzerland 41,326 km², Germany 354,965 km²,
  the whole layer 513 million km².
- **A point** is placed by bounding box and ray casting over all rings (holes included), within milliseconds: Zurich
  (47.377, 8.542) lies in a Swiss urban unit of the Western European broadleaf forests (PA0445), watershed 23596.

**Coordinates of a process.** A process of a model can have coordinates, `lca_wrench_lat` and `lca_wrench_lon`
(WGS84) in its data. In its data sheet, the location is chosen from the list of the locations in the project's data
(or typed), and **On the map …** opens a map of the layer: drawn from the loaded layer itself (no network), the land
units of the view as paths per country, simplified to the pixel (`/api/regional/map`). A click sets the point; the
mouse wheel or + and − zoom, dragging moves the map. The dialog outlines the unit at the point and names its ids:
the unit (OBJECTID of the universal layer), country, ecoregion, watershed (BAS34S_ID), marine ecoregion, FAO
fishing area. **Apply** stores the coordinates with the process, and, if ticked, sets the location to the unit's
country (ticked by default where the location is empty, global or another place). The sheet then shows "Map: lat,
lon" and the unit, and next to a location from the list what it stands for (a country's name, "part of Canada",
"region, 45 countries", "unknown location"). Only processes of models are read for coordinates (LCA Wrench gives them
to no other); the map needs the layer loaded, without it the coordinates can be typed in.

**Search by place name or postcode** ("8610 Uster", "Stuttgart", an address): OpenStreetMap's Nominatim, through LCA
Wrench's server (`lca_wrench/geocode.py`). It is off until allowed once in the dialog: then the text typed, and for
the address at a clicked point the coordinates, go to nominatim.openstreetmap.org with a User-Agent naming the
application, nothing else (no project, no user); at most one request per second, answers kept for the session.
Picking a result sets the point and zooms to it; the dialog shows its address (municipality, postcode, district,
state) beside the unit's ids. Data © OpenStreetMap contributors (ODbL). Google's geocoding would need an API key with
billing.

**Copying a model to another region** ("Move to another region …"): the region is chosen from the list or with
**On the map …** (search or click): the region becomes the point's country and the processes of the copy get the
point. Without a new point, the copy leaves the original's coordinates and freshwater types behind: they belong to the
original's place.

**New processes and copies of a process.** The form of a new process ("+ Activity") has **On the map …** too: the
point, and if ticked its country as the location, go with the process when it is created (one undo removes both). A
process duplicated in its model, copied into another model, or exported to Excel and imported again keeps its
coordinates and freshwater type: it stands for the same place. A location typed or chosen in the data sheet that lies
elsewhere than the point (another country, or a region without the point's country) removes the point, which would
otherwise still decide the factors; a note says so, and undo brings it back. GLO, RoW, unknown codes and regions that
contain the point's country keep it.

**Which factor.** For a flow with factors by spatial unit:

- a process with coordinates gets the factor of the unit at its point, at the finest level the method has a factor for
  (unit, watershed, ecoregion, marine ecoregion, fishing area); where the method has none there, the country the point
  lies in (rules below);
- any other place gets the **area-weighted mean over its country's units**, a unit without a factor counted with the
  normal factor; a country without any unit with a factor keeps the normal factor. A region averages its countries as
  below. The method's own factor for a country wins over the mean.

**The switch "Use the coordinates of processes"** (on by default, registry key `regional_points`) chooses the level for
processes with coordinates: off, their location code counts as for every other process. Without the layer, factors by
spatial unit apply nowhere and the method's normal factors do.

`GET /api/regional/unit?lat=…&lon=…` gives the unit at a point (country, ecoregion with name, watershed, marine
ecoregion, fishing area, urban or not, area), for the location picker.

## Tables of factors by spatial unit

Start → **Impact methods → Factors by spatial unit (CSV) …** loads a table of factors for the layer's units, watersheds
or ecoregions and writes its methods into the open project. The table stays on this computer
(`lca-wrench-regional/units/`); each method is linked to it (metadata `lca_wrench_units`) and keeps only its normal
factors in Brightway, so bw2calc gives the normal result. The layer must be loaded first. The upload is streamed to
disk, so a table of several hundred MB does not sit in memory.

**PM health impacts per unit** (Oberschelp, Pfister, Hellweg 2020, ES&T, doi 10.1021/acs.est.0c05691): the table
"6_CFs_LCI-LCIA_universal_matching_polygons.csv" gives, for each of the layer's 50,626 units (by OBJECTID), DALY per kg
of PM2.5, SO2, NOx and NH3 for four emission heights, three effect models and each month and time of day. LCA Wrench
keeps the annual, day-and-night averages (48 columns) and writes three methods, "Oberschelp et al. 2020 ·
Particulate matter, human health · Average / Marginal / Linear" (DALY/kg). Before that it checks that the table's
units are the loaded layer's (their watersheds agree).

- **Flows**: PM2.5 ("Particulate Matter, < 2.5 um", "Particulates, < 2.5 um", EF's "Particles (PM2.5)" and
  "Particles (PM0.2 - PM2.5)"), sulfur dioxide, nitrogen oxides and nitrogen dioxide (as NOx), ammonia, to air.
- **Height from the compartment** (`unit_tables.height`): close to ground, urban (ecoinvent 2 "high. pop.") and air
  without a height → ground level (2 m); low stack → 25 m; "non-urban air or from high stacks", high stack and
  ecoinvent 2 "low. pop." → 100 m; very high stack → 250 m. Indoor, the stratosphere and long-term emissions keep no
  factor here.
- **Normal factor**: the area-weighted mean over all units with a factor (a polygon repeated at sea counted once): the
  global counterpart of the table's location-unweighted factors. A process with coordinates gets its unit's factor, a
  country the area-weighted mean over its units, a region the average of its countries, GLO and RoW the global mean.

**Water scarcity per watershed, AWARE 1.2** (WULCA; Boulay et al. 2018): "AWARE_watersheds_v12_….xlsx" (Start → Impact
methods → **Download open data …** fetches it from WULCA's server, or **Factors by spatial unit (CSV) …** loads your own
copy), sheet AWARE100, the annual factor for unspecified use (`YR_TOT`) of the 11,050 WaterGAP watersheds (`BAS34S_ID`, the
layer's watersheds; 10,337 with data) and each watershed's water consumption. Loading writes the method
"AWARE 1.2 · Water scarcity · Annual, unspecified use" (m3 world eq. deprived). Its flows and their signs are those
of the project's water use method with AWARE's world factor ±42.95 (EF 3.1: withdrawals positive, releases negative;
ecoinvent's EF 3.1: water evaporated); for each list of elementary flows, of several such methods the one with the
most of the list's flows, as two methods may count consumption on different flows and both together would count it
twice (a project with two ecoinvent versions has a method per list). The normal factor is the world factor 42.95. A
process with coordinates gets its watershed's factor (near Zurich 0.761 instead of 42.95). A country
gets the mean over its units weighted by consumption, a watershed's consumption shared among its units by area
(Switzerland 1.71). The method takes its factors from the AWARE table alone: the JRC's EF 3.1 country factors do not
apply to it. **Add the methods of the tables to this project** (Start) writes it into a project opened after loading.

A list without such a water use method (BAFU 2025 has only Ecological Scarcity 2021) has its flows found by name and
compartment, as AWARE counts consumption: water withdrawn (resources) +1, water released to freshwater (rivers, lakes,
groundwater, unspecified) -1, per m3; a flow in kilograms or litres counts per 1000 (BAFU 2025 releases plain "Water"
in kilograms). Water released to the sea, sea and salt water, long-term releases and water to air (the evaporation is
the difference) count not. Turbine water counts withdrawn and released alike: BAFU 2025 gives the turbine water of a
hydropower plant back as plain "Water", so leaving out its withdrawal would turn the release into negative
consumption. In BAFU 2025, 216 flows: 195 named after a country or region.

A flow named after a country ("Water, unspecified natural origin, ES", BAFU 2025) or with a location of its own (a
country copy, "Water, AT") is that country's water wherever the process is: its normal factor is the country's mean
(a region's: the mean over its countries, one without a factor at the world factor; "Europe" is RER), and a point
refines it only when the point lies in that country (`regional.Table.home`). In BAFU 2025 most such flows sit in
datasets of other countries: a Belgian dataset carries the water of its Spanish supply chain.

What the data give then: 1 kWh of Swiss low-voltage electricity 0.0120 m3 world eq. with the normal factors and 0.0026
by place. Where turbine water given back exceeds the turbine water taken (hydropower in the supply chain of primary
aluminium, RER: about 0.16 m3 per kg more given back), the result by place can turn slightly negative (aluminium
-0.006 against 0.377). The Spanish strawberries of BAFU 2025 release 7718 m3 of Spanish water per kilogram and take
0.117 m3: some -604,000 m3 world eq. per kg, a unit error in that dataset (BAFU 2026, with EF 3.1: -331,500).

The same watershed factors apply to the EF 3.1 water use methods of the project too, on their flows with the world
factor; a country copy of a flow keeps its own factor there. The methods written from these tables get no completed
factors ([completed-factors.md](completed-factors.md)): what they leave out (water to the sea, PM emitted into the
stratosphere) they leave out on purpose. AWARE's own country factors weigh consumption by grid
cell; where the JRC's EF 3.1 country factors are loaded, they win for a country in EF 3.1, and the watershed factor
applies to processes with coordinates.

**Land use per ecoregion** (Scherer, Rosa, Sun, Michelsen, De Laurentiis, Marques 2023, "Biodiversity impact
assessment considering land use intensities and fragmentation", data on Zenodo, doi 10.5281/zenodo.10114493,
CC BY 4.0; the land use model of GLAM): "CF_domain.csv" gives the potentially disappeared fraction of species
(all eukaryotes) per WWF ecoregion (825; `eco_id` 10101 in realm AA is `AA0101`) and land use class (cropland,
pasture, plantation, managed forest, urban; minimal, light or intense use), for occupation and transformation,
average and marginal, regional and global. "CF_domain_global.csv" adds the global factors weighted by land use, as
GLAM uses them; without it, the normal factor is the area-weighted mean over the layer. Loading writes four methods,
"Scherer et al. 2023 · Land use, biodiversity · Average / Marginal, global / regional PDF" (PDF·yr). A land use flow's
class follows GLAM's matching of the EF 3.1 land use types (`unit_tables.LAND_TYPES`, from GLAM's matching table
V1.0.2024.10): EF 3.1 flows by name ("Forest, Natural" occupation, "From Arable" and "To Arable" transformation), the
ecoinvent flows through the flow mapping to EF 3.1, BAFU 2025's flows (codes of their own) by the name of the
mapping's ecoinvent flow ([flow-mapping.md](flow-mapping.md)), else by their own name in EF 3.1's words
(`unit_tables._land_by_name`: annual crop is arable, pasture and meadow pasture/meadow, tropical rain forest natural
forest, sealed soil artificial areas; a country at the end left out, then qualifiers GLAM's matching does not know,
so "forest, intensive, normal" is "forest, intensive"). In BAFU 2025, 139 of its 152 land use flows get a class.
Transformation from a class counts negative, to a class positive. Land use types GLAM does not match (glacier, water
bodies, seabed and other marine areas) get no factor. Near Zurich (Western
European broadleaf forests, PA0445), intensive arable land occupies 1.14e-15 PDF·yr per m²·yr (global PDF, average).

GLAM's own files (the public 1.1 beta, the researcher files and the 1.0 release V1.0.2024.10) give land use and water
consumption only per country; the native data they name are Scherer et al. (ecoregions) and, for water, Pierrat et
al. 2023 on basins of their own, which are not the layer's watersheds.

**A table of your own** (CSV with `,` or `;`, or XLSX): a key column `BAS34S_ID` (watershed), `eco_code` (WWF
terrestrial ecoregion, e.g. PA0445; numbers there read as marine ecoregions, as `ECO_CODE` in the layer), `OBJECTID`
(unit) or `F_CODE` (FAO area); a column `flow` with the flow's UUID or code (ecoinvent flows also through the flow
mapping); a column `factor`. A row with the key GLO (or empty) gives the flow's normal factor; without one, the
area-weighted mean over the layer. Factors for water use per watershed and for land use per ecoregion link this way
to the layer directly. One method per table, "Factors by spatial unit · <file name> · <level>".

## LC-IMPACT 1.3 and AWARE 2.0 per unit of the layer

**The data.** The LCA Wrench site data, release 2 ("lca-wrench-site-data-2.zip", 40.7 MB,
[github.com/stephan-pfister/lca-wrench-site-data](https://github.com/stephan-pfister/lca-wrench-site-data/releases/tag/v2)),
give the factors of LC-IMPACT 1.3 (Verones et al. 2020, doi 10.1111/jiec.13018; data Zenodo 6200606, CC BY 4.0) and
AWARE 2.0 (Seitfudem, Berger, Müller Schmied, Boulay 2025, doi 10.1111/jiec.70023; data Zenodo 15133241, CC BY 4.0)
for each of the layer's 50,626 units, built from each source's native map: by id where the source uses the layer's
keys (AWARE 2.0's basins and LC-IMPACT's water for human health by `BAS34S_ID`, land stress by WWF `eco_code`), else
as the area-weighted mean of the source's cells or polygons in the unit on a 0.05° grid. With them come each method's
global factor, its own factors per country (AWARE 2.0 also per ecoinvent region and part of a country: RER, RAS,
US-TX, CN-SGCC …) and LC-IMPACT's toxicity per substance, compartment and sub-continental zone. Start → Impact methods →
**Download open data …** downloads the zip (checked by its SHA-256), or **Factors by spatial unit (CSV) …** loads your
own copy (the zip is recognised). Three of its files are read, and of them only the 39 factor columns, the units'
watershed and toxicity zone, the long-term toxicity and the global and country factors of these columns
(`layer_methods.COLUMNS`); they are kept as one file of 5.2 MB (`lca-wrench-regional/units/site-data.npz`), the zip
is removed. The zip also holds AWARE 1.2's and GLAM's factors, whose licences are not stated (regional-data.md), the
layer's polygons and a base map: none of it is read or kept. `scripts/slim_site_data.py` builds a zip of only what is
read (6.7 MB, CC BY 4.0 sources only, reproducible); it is not published, so the app downloads the full release.

The data key their units by `unit_id`, the layer's OBJECTID: both are the OBJECTID field of the layer's shapefile, and
reading checks it against the loaded layer as for the PM table (the units' watersheds agree for at least 99 %). The
layer itself is needed only for points: country and global factors work without it.

**The methods** (17), family "LC-IMPACT 1.3" or "AWARE 2.0", with the choices of the site methods these data were
built for (an earlier implementation of LCA Wrench):

| Method | Unit | Native resolution | Flows |
|---|---|---|---|
| Land stress · Occupation, marginal | PDF·yr | WWF ecoregion | occupation (m²·yr) |
| Land stress · Occupation and transformation, marginal, 100 years / infinite | PDF·yr | WWF ecoregion | occupation; transformation (m²) to a type +, from a type − |
| Terrestrial acidification · Ecosystem quality | PDF·yr | 2.5° grid | NH₃, NOx (NO and NO₂ as NOx), SO₂ and SOx to air |
| Freshwater eutrophication · Ecosystem quality | PDF·yr | freshwater ecoregion | P to water and to soil, as P |
| Marine eutrophication · Ecosystem quality | PDF·yr | river basin | N to water and to soil, as N |
| Particulate matter formation · Human health | DALY | TM5-FASST region | PM2.5 (PM0.2 and PM0.2–2.5 too), NH₃, NOx, SO₂ to air |
| Photochemical ozone formation · Human health / Ecosystem quality | DALY / PDF·yr | TM5-FASST region | NOx, NMVOC to air |
| Water consumption · Ecosystem quality, all effects / certain effects | PDF·yr | 0.05° grid | water use (as AWARE 1.2) |
| Water consumption · Human health, marginal | DALY | WaterGAP watershed | water use (as AWARE 1.2) |
| Human toxicity · All effects, long-term | DALY | sub-continental zone | substances by CAS number, metals by ion |
| Freshwater ecotoxicity · All effects, long-term | PDF·m³·d | sub-continental zone | substances by CAS number, metals by ion |
| AWARE 2.0 · Water scarcity · Annual, unspecified / agricultural / non-agricultural use | m³ world eq. deprived | AWARE 2.0 watershed | water use (as AWARE 1.2) |

- **Marginal or average**: marginal where LC-IMPACT gives both (land stress, water for human health); land stress as
  the median (not its 95 % bounds). The other categories have one approach in the data.
- **Global factors** are LC-IMPACT's and AWARE 2.0's own (AWARE 2.0: 39.5, 43.1 agricultural, 17.9 non-agricultural),
  except water consumption for human health: LC-IMPACT publishes none, and the 1.86e-6 DALY/m³ used is LCA Wrench's,
  LC-IMPACT's country factors (162 in the data) weighted by each country's human water consumption (AWARE 2.0's, WaterGAP 2.2e;
  about half of it from India). The method is marked **use with care** for it.
- **Land**: LC-IMPACT's six types (annual crops, permanent crops, pasture, urban, extensive and intensive forestry);
  EF 3.1's land use types map to them (`layer_methods.LCI_LAND`: arable and agriculture are annual crops, greenhouses
  and traffic areas urban, "forest, used" intensive forestry). Natural forest, shrub land, fallow, green areas,
  plantations, "unspecified" and water bodies get none. Flows as for Scherer et al. (`unit_tables._land_flows`): EF
  3.1 by name, ecoinvent through the flow mapping, BAFU 2025 by name in EF 3.1's words; a name with qualifiers is cut
  back only to a type it is ("annual crop, non-irrigated, fallow" is fallow, not arable). In BAFU 2025: 41 occupation
  and 74 transformation flows.
- **Nutrients** as P or N with GLAM's conversion factors (phosphate 0.326, phosphoric acid 0.316; ammonium 0.777,
  nitrate 0.226, nitric acid 0.222, nitrite 0.304), to surface, unspecified and ground water (nitrate in groundwater
  reaches rivers) and to agricultural, forestry and unspecified soil. Not to the sea, and no N from air: LC-IMPACT's
  factors for N directly to the sea (large marine ecosystems) and for P from erosion are in the data but not used.
- **Air**: every compartment but indoor, the stratosphere and long-term emissions included; NMVOC as the aggregate flow.
- **Water**: the flows and signs of AWARE 1.2 in LCA Wrench (`unit_tables._water_flows`): those of the project's water
  use method at AWARE's world factor (EF 3.1), else by name and compartment, withdrawals minus releases to freshwater,
  per m³; a flow named after a country ("Water, unspecified natural origin, ES") is that country's water. So AWARE
  1.2, AWARE 2.0 and LC-IMPACT count the same water.
- **Toxicity**: USEtox 2.1 in LC-IMPACT, all effects, long-term only: its 100-year factors are not regional (the
  100-year ecotoxicity carries the global value in every zone, the 100-year human toxicity exceeds the long-term one
  in several zones), and "certain effects" holds values for metals only. Substances by CAS number without leading
  zeros; metals by element and valence ("Zinc II", "Copper, ion", "Chromium VI"; an element alone takes its usual ion:
  Zn(II), Cu(II), Cr(III), As(V), Sb(V), Fe(III) …). Compartments: urban air (close to ground, high population),
  industrial indoor air (indoor), rural air (every other air), fresh water (surface, unspecified, ground), sea water,
  agricultural and natural soil; long-term and fossil water none. In BAFU 2025: 487 flows for human toxicity, 626 for
  ecotoxicity. Ecotoxicity is in PDF·m³·d and cannot be added to the PDF·yr of the other methods.
- **Flows by name and compartment** (`layer_methods.ecoinvent_form`): ecoinvent 3's names as they are, EF 3.1's
  compartments and names translated ("Emissions to fresh water" is surface water, "Particles (PM2.5)" PM2.5,
  "Nitrogen dioxide" NOx …; EF's "Water" without a sub-compartment holds only water returned to the sea in BAFU 2026
  and gets no toxicity compartment), BAFU 2025's ecoinvent 2 compartments in ecoinvent 3's words.

**Which factor a process gets** (regional.py, as for every method):

1. a process with coordinates: its unit's factor; for toxicity the factor of the unit's zone;
2. its location's own factor in the method: a country's (not the area mean of its units), for AWARE 2.0 also an
   ecoinvent region's or a part of a country's; toxicity: the country's zone (Australia: the continent Oceania), and
   for RER, "Europe without Switzerland", ENTSO-E, RNA, RLA, RAF, RME and RAS their continent (OCE is BAFU's oceans:
   none). A country without a factor of its own takes the area mean of its units, a part of a country its country's;
3. another region: the mean of its countries, weighted by production as always;
4. GLO, RoW: the global factor.

The site methods took the global factor in 3 and for a country without a factor of its own; here the general rules of
LCA Wrench apply. A table's factors by country count as the method's rows with a location (`regional.Table.factors`,
one mapping per flow; not listed row by row in the CSV of factors by location).

**Toxicity by zone, and what it costs.** The zones (16 sub-continental zones, 8 continents and the global default of
Kounina et al. 2014) come without a map; the site data give each unit the zone of its country at the centre of its
bounding box, with the borders split by coordinates in 13 countries (Alaska, northern Canada, Russia, Scandinavia,
Australia, western China …), and each country and ecoinvent region a zone. A toxicity flow then needs no rows by
location: one row of 25 factors per substance and compartment, read as a mapping of units (by each unit's zone) and
one of places (by each country's or region's zone). The method holds one row per flow (its global factor); on BAFU 2025
with the layer loaded, its factors by location are built in 0.4 to 0.5 s and a product's first score takes about 0.2 s
more than with a method of a few flows (later scores: cached). Both methods are marked **use with care**: the zones'
borders were derived for LCA Wrench.

**Checked** against the site methods at four points of the real layer (units Seville 44286, Zurich 42309, São Paulo
37425, Delhi 33321) and their countries, for NH₃ to air (acidification, particulate matter), phosphate and nitrate to
rivers, NOx (ozone formation), occupation of annual crops, river water (LC-IMPACT for ecosystems and human health,
AWARE 2.0) and cadmium to air and zinc to rivers (toxicity): the unit, the country and the global factor agree to the
last digit in all 11 × 4 cases. For example AWARE 2.0: Seville 96.1 (Spain 73.5), Zurich 1.44 (Switzerland 1.54), São
Paulo 1.04 (Brazil 5.58), Delhi 36.6 (India 36.2), global 39.5.

**Limits.** A unit's factor is the area mean of the native map inside it: a large unit can differ from the point (a
unit of 140,000 km² in Iowa spans several 2.5° acidification cells). LC-IMPACT's acidification has a heavy tail, so a
unit can lie far above its country's factor, which LC-IMPACT weights by emissions (Seville 2.1e-13 against Spain's
1.1e-14 PDF·yr/kg NH₃). LC-IMPACT's freshwater eutrophication comes from its polygons per freshwater ecoregion: its
rasters of the same factors are about 10⁶ too small and were not used. AWARE 2.0 re-cut some basins: 564 units take
the overlay of its basin polygons, 4,834 land units (ice, cold deserts, Greenland) have no factor and take their
country's, else the global one. LC-IMPACT's water consumption for human health is zero where its model sees no
malnutrition risk (Spain; Switzerland 1.9e-10 DALY/m³).

## GLAM toxicity: factors by freshwater type

GLAM, the Global Impact Assessment Method of the UNEP Life Cycle Initiative (beta 1.1, Zenodo record 20630461, 24 June
2026, CC BY 4.0), publishes a public and a researcher workbook per impact category. Start → **Impact methods → GLAM
(Excel) …** reads them and writes the methods (a few minutes per file; several files at once):

- **The public workbooks** ("GLAM_HH_Human_Toxicity.xlsx", "GLAM_EQ_FW_Ecotoxicity.xlsx") become Brightway methods
  of the open project, family "GLAM": human toxicity midpoint (cancer, non-cancer general, non-cancer reproductive and
  developmental), damage (total) and the damage by effect "for analysis only"; freshwater ecotoxicity midpoint and
  damage. Their flows are found by the EF 3.1 UUID and, through the flow mapping, as ecoinvent flows. The flows of
  BAFU 2025 (codes of their own) are found by the name of the mapping's ecoinvent flow ([flow-mapping.md](flow-mapping.md)),
  else by CAS number and compartment where the workbook has exactly one EF flow with them: in BAFU 2025 about 500
  flows for ecotoxicity and human toxicity each; each factor reached by name equals that of its EF flow in a BAFU 2026
  project (checked on all 444 and 434). Factors without an EF 3.1 flow (new substances, applications to products)
  have no Brightway flow and are left out.
- **The researcher workbooks** ("GLAM_researcher_…", given on request) give the factors of metal ions (15 for
  ecotoxicity, 9 for human toxicity) for three kinds of receiving freshwater, by water chemistry: world neutral with
  medium hardness and DOC; alkaline with high to medium DOC; acidic with low hardness and DOC. The public workbook
  keeps their average: each public metal factor is the mean of the researcher's average factors of the compartments
  behind it ("air, unspecified" the mean of urban and rural air, "water, unspecified" of fresh and sea water, and so
  on; checked on all 270 ecotoxicity and 176 human toxicity rows). With a researcher workbook loaded, each metal flow
  of the method gets one row per type, `(flow, factor, ("freshwater", type))`: the same mean with that type's
  factors. (The researcher workbooks are not public: no number of them is quoted here or in the tests.)

A process of a model gets the factor of its **freshwater type** (`lca_wrench_freshwater`: neutral, alkaline or
acidic), chosen in its data sheet once the project has GLAM methods; without one, GLAM's average applies, as in
bw2calc. Neither workbook says which type applies where, so no location gets a type by itself. The workbooks are kept
next to `lca-wrench.json` (`lca-wrench-regional/glam/`) and bundled nowhere; **remove** forgets a workbook, the methods
written from it stay in the projects. In another project, **Add the GLAM methods to this project** writes them there.

The other categories' public workbooks (acidification, eutrophication, fine particulate matter, water, land use, climate
change and more; [regional-data.md](regional-data.md)) are read the same way. Where GLAM gives factors by country, each
becomes a row with that country, `(flow, factor, "CH")`, next to the global row (GLO). GLAM's files lose Namibia's ISO2
code: "NA" reads as "not available" where they are made, so its rows have only the ISO3 code "NAM". LCA Wrench takes
them as Namibia's (`glam.location`); taken as rows without a place they replaced the global factor (sulfur dioxide 2.82
instead of 1 kg SO₂ eq.). Only GLO is the world, and a place without a country code is left out.

## Which factor an activity gets

For each flow with factors by location, the activity's location decides; the first rule that applies wins:

0. **A class or a point.** A process with a freshwater type gets the factor of its type (GLAM). A process with
   coordinates, with the layer loaded and the switch on, gets the factor of its spatial unit, else what follows for
   the country its point lies in.
1. **The location's own factor**, else, for factors by spatial unit, the area-weighted mean over the country's units.
   Codes that changed are read both ways: RS and ME read CS (EF 3.1 still uses Serbia and Montenegro), XK reads RS
   or CS, CW, SX and BQ read AN, UK reads GB and EL reads GR.
2. **A part of a country** (CA-QC, US-WECC, CN-SGCC, IN-Western grid): the factor of the country.
3. **A region** (RER, RAS, RLA, ENTSO-E, UCTE, NORDEL, "Europe without Switzerland", "RER w/o CH+DE" …) without a
   factor of its own: the average over its countries, **weighted by production**, from the first source that has
   it:
   1. the production volumes of the datasets with the same name and product in those countries, as ecoinvent and
      premise record them on the reference product exchange. ecoinvent avoids datasets that overlap a region (a
      country with its own dataset is cut out of it: "Europe without Switzerland"), so few region datasets have such
      national datasets;
   2. the output of the dataset's industry in each country, from the project's EXIOBASE (see below);
   3. equal weights (BAFU without EXIOBASE, a dataset without a sure industry).

   An EXIOBASE dataset in one of EXIOBASE's five rest-of-world regions (WA, WE, WF, WL, WM) is such a region as
   well: the countries of that region, weighted by their GDP, the same countries and shares as below. Only datasets
   of an EXIOBASE database count, since WF is also the country code of Wallis and Futuna.

   A country of the region without a factor of its own counts with the method's normal factor.
4. **GLO, RoW and unknown locations** keep the method's **normal factor**: the result without factors by location.
   For RoW this is the world average; BAFU uses OCE for the oceans (ships), so OCE is not taken as Oceania.

The normal factor is the one the calculation uses anyway: the method's global factor, together with the flow mapping
and the completed factors where those apply. Factors by location apply to the flows they are given for; a flow that
gets its factor through the flow mapping or the completion keeps that normal factor everywhere.

### Weights from EXIOBASE

When the project holds EXIOBASE 3 (imported in LCA Wrench, see [data.md](data.md)), its gross output weighs a
region's countries. bw2io keeps the output of every sector and region as the dataset's "production volume" (EXIOBASE's
`x.txt`, million euro); an industry table is taken first, else a product table, whose industry output is the sum of
its products'. The industry of a region dataset is found as for "Other database" (`sectors.py`, the sector matching of
Peng & Pfister 2023): by its ISIC class, by a rule on its name and product, or by its category. A dataset whose
industry would come from the words of its name alone keeps equal weights. A country EXIOBASE lists gets the output of
the industry there; a country of one of the five rest-of-world regions (RoW Europe, Africa, America, Asia and Pacific,
Middle East, from Peng & Pfister's region matching, else by continent) a share of that region's output by its GDP
(World Bank, 2022 or the nearest year, bundled in `lca_wrench/data/regions`, CC BY 4.0): in RoW America, Argentina
weighs about 340 times as much as Antigua and Barbuda. A country without a GDP value (Eritrea, Gibraltar, North
Korea, the Vatican) gets no share. Model processes in a region are weighted equally.

### Countries of a region

`regions.members` lists the countries of the regions ecoinvent and BAFU use, from the UN M49 geographic regions
(UN Statistics Division), sovereign states plus Taiwan, Hong Kong, Macao and Kosovo; dependent territories are left
out so that they do not weigh like countries in an equal average.

| Code | Countries |
|---|---|
| RER | M49 Europe, plus Cyprus and Turkey (ecoinvent has "Europe, without Russia and Turkey") |
| RAS, RAF, RLA, RNA | M49 Asia, Africa, Latin America and the Caribbean, Northern America (US, CA) |
| RME | Middle East: BH IR IQ IL JO KW LB OM PS QA SA SY AE YE |
| SAS, WEU, EEU | M49 Southern Asia, Western Europe, Eastern Europe |
| APAC | M49 Eastern, South-eastern and Southern Asia, and Oceania |
| CPA | Centrally Planned Asia (IEA, IIASA): CN HK KH KP LA MN MO VN |
| ENTSO-E, UCTE, NORDEL, CENTREL | Members of the grids (ENTSO-E as in ecoinvent 3, UCTE the continental area) |
| NAFTA | CA MX US |
| ASCC, ERCOT, FRCC, HICC, MRO, RFC, SERC, SPP, TRE, WECC; NPCC | US; US and CA (NERC regions) |
| UN-AFRICA, UN-AMERICAS, UN-ASIA, UN-EUROPE, UN-OCEANIA; UN-EASIA, UN-SEASIA, UN-SAMERICA … | The M49 regions and sub-regions |
| RoE | Rest of Europe, specific to each dataset like RoW: taken as Europe (RER) |
| IAI areas (aluminium) | Africa, North America, South America, EU27 & EFTA, Gulf Cooperation Council, Asia without China and GCC, Russia & RER w/o EU27 & EFTA; Russia and Eastern Europe (BY MD RU UA); Western and Central Europe (RER without those) |
| "Europe without …", "RER w/o …", "UCTE without …", "ENTSO-E without …"; "Asia without China" | The base region without the named countries or regions |

A code that is not in the table is "unknown" and keeps the normal factor.

## Where it applies

Everywhere the engine calculates: scores, unit scores, single scores (each part is its category's result),
contributions by activity and by flow, the supply chain tree and Sankey, the comparison of products, calculation
setups, the data sheet of an activity (its emissions with the
factors of its location), "Why different?", the comparison of versions (a dataset that moved to another place shows
the change of its factor as part of its contribution), "Other database" (on this side the factor each flow gets on
average over the model's processes; on the other side the model's own emissions get the factors by location of the
method there, at the same places: each model process's location and coordinates), the cross-check with bw2calc, Monte
Carlo and the sensitivity analysis (rank correlation, contribution to variance, Sobol indices: its draws are scored as
in Monte Carlo, and the derivative of the score by an emission is the factor of that entry at its place). In Monte
Carlo and the sensitivity analysis the factors by location are fixed values; elsewhere the method's sampled factor
applies.

Some methods carry a mark from their source, shown with the method in the list and above its result: GLAM's methods
in regional species loss (unit "regional PDF…") and the regional PDF methods of Scherer et al. are **not
recommended** (global species loss is the indicator to compare products with), as are GLAM's freshwater ecotoxicity
factors, "under correction" in its record; the other GLAM methods are marked **use with care** (beta, not intended to
be cited; damage factors for analysis only). LC-IMPACT's water consumption for human health (its global factor is
LCA Wrench's own) and its two toxicity methods (zone borders derived for LCA Wrench) are marked **use with care** too.
Stored as method metadata `lca_wrench_caution` (`glam.caution`, `unit_tables.REGIONAL_PDF`, `layer_methods.METHODS`).

The engine keeps a matrix R of the shape of the biosphere matrix B, R = (factor at the activity's place − normal
factor) × B, so the characterized biosphere matrix is diag(c) B + R and the direct impacts are Bᵀc + 1ᵀR. A method
without factors by location has no R, and every number stays exactly what it was before.

## In the interface

- **Result, Contributions, by location**: the impact by the location of the activities that cause it (their direct
  emissions and resource uses), with share, number of activities, and with factors by location what they change there
  and how the factor was found (factor of the location, of the country, average of the countries by production volume,
  by the industry's output in EXIOBASE, by GDP or weighted equally, normal factor). The rows add up to the score. Also
  in the Excel and CSV export.
- **Switch**: "Apply factors by location" above the result, shown when the method has such factors. On by default;
  it applies to all calculations (registry key `regional`).
- **Chip** "with factors by location" next to the score: how many activities use the factor of their location and by
  how much this changes the result.
- **Result, Inventory**: "Factors by location as CSV" lists every factor by location of the method: flow, location,
  factor, normal factor and whether it comes from a row with a location, a country copy or a loaded file.
- **Load country factors from the EF 3.1 file …** above the result of a method on water, land use, acidification or
  eutrophication; once loaded, the result names the file the method uses, with **remove**.
- **Load layer …** above the result of a method with factors by spatial unit; once loaded, the switch **Use the
  coordinates of processes** and **Remove layer**. In the result by location, how a factor was found also reads
  "factor of the unit at the point", "area mean of the units" or "factor of the freshwater type".
- **Data sheet of a model process**: the location from the list, **On the map …** (the point, the unit there and its
  ids), and the freshwater type (GLAM).
- **Method choice**: the methods written from data by place (tables by spatial unit, GLAM) form the section
  "Regionalized methods"; a symbol at each method gives the resolution of its factors (🌐 global, 🏳 by country, 🗺 by
  spatial unit), shown as a chip in the result (`regional.resolution`).
- **Start → Impact methods → GLAM (Excel) …**: the GLAM workbooks, with the methods they gave.
- **Start → Impact methods → Factors by spatial unit (CSV) …**: the PM table of Oberschelp et al., the site data zip or
  a table of your own, with **remove**.

## Validation

`tests/test_regional.py` checks on the BAFU 2025 data, against an independent calculation from bw2calc's inventory
(supply and biosphere matrix, each entry with the factor of its activity's location by the rules above written out a
second time): the scores of two products to 1e-9 of the gross impact, the production volume weights on a small
database, country copies, an own model process, the data sheet, Monte Carlo draws against bw2calc with the same seed
(1e-8), the sensitivity analysis's draws against Monte Carlo's (1e-10) and its factor per emission against the rules,
"Other database" against the same database (the model's own emissions at its place's factor on both sides), the
cross-check with bw2calc, and that methods without factors by location give bit-identical results with
the switch on and off and agree with bw2calc. A small workbook in the form of the JRC's checks reading, matching by
the defaults (a method with other factors gets nothing), the precedence of the method's own rows, the result against
the same independent calculation, removing the file and the API. Contributions by activity, by flow and by location add up to the score,
and the parts by location add up to the difference the factors by location make.

`tests/test_spatial.py` writes a small shapefile and description of the layer's shape (squares in three countries,
one with a hole and a unit inside it, a sea polygon repeated for two FAO levels) and checks the areas against
R² Δλ (sin φ2 − sin φ1) to 1e-12, points (inside a hole, at sea, outside every unit), the area-weighted country means,
model processes with and without coordinates (the unit's factor, the country's mean, a region's average, the switch,
removing coordinates and the layer), Monte Carlo, a background product against the independent calculation (1e-9),
and the API. `tests/test_glam.py` writes a public and a researcher workbook of GLAM's shape and checks the methods
written, the factors by type (GLAM's mean over the compartments behind a public one), processes by freshwater type
(exact), that bw2calc keeps GLAM's average, and the API. `tests/test_units.py` writes a PM table in Oberschelp's
layout and a table by watershed for the same stand-in layer and checks the heights by compartment, the methods
written, their normal factor (the area-weighted mean), processes at a point, in a country, in a region and without a
unit, the effect models, removing the table, and the API; an AWARE table on a water use method (watershed at a
point, withdrawals and releases, the consumption-weighted country mean, a country copy left alone, the world factor
where no watershed has one) and AWARE's own method (the flows of the water use method with the most flows at the world
factor, not those of a second one counting evaporation, a country copy with its country's mean and refined by a
point inside its country only, bw2calc's result where only normal factors count, no JRC country factors), AWARE by
name and compartment on the real BAFU 2025 flow names (withdrawals and releases, kilograms, turbine and fossil water,
what is left out, flows named after a country or region with and without a point, a hydropower plant at zero, a
release to the sea without a completed factor; no method without water flows); Scherer et al.'s tables (eco_id to the WWF code, the global factors by land use weighting,
the four methods, occupation and transformation with their signs, processes at a point and per country). The reading of the real layer (50,626 units; Zurich, Madrid,
Sydney, Manaus, the North Sea, Simferopol) and of the real GLAM workbooks was checked on this computer; neither is in
the repository.

`tests/test_layer_methods.py` writes a zip of the site data's shape for the same stand-in layer and checks the reading
(only the columns needed; units that are not the layer's refused), the 17 methods and their normal factors, flows of
EF 3.1, ecoinvent 3 and BAFU 2025 by name and compartment, toxicity by CAS number and metal ion, processes at a point,
in a country (the method's own factor, not the area mean), in a country without one, in a part of a country, in a
region and GLO, water of a place of its own, toxicity by the zone of a unit, a country and a region (OCE excluded), a
small model against bw2calc's inventory with each entry's factor worked out independently, and the download.

## Not yet

- Country means are area-weighted (AWARE: consumption by watershed, shared by area); the published country factors
  weigh by grid cell, so they differ (AWARE Switzerland: 1.71 here). LC-IMPACT and AWARE 2.0 use their own.
- LC-IMPACT's average approaches, the 95 % bounds of land stress, N directly to the sea, P from erosion, 100-year and
  "certain effects" toxicity; AWARE 2.0's monthly factors.
- A slim release of the site data (`scripts/slim_site_data.py`, 6.7 MB): the app downloads the full one.
- Water consumption per watershed for ecosystems (GLAM, Pierrat et al. 2023): its basins are not the layer's.
- PM by month or by day and night (the PM table has them); only the annual averages are kept.
- Freshwater types by place: a map of GLAM's types by watershed would give every process its type from its location.
- RoW as the countries the sibling datasets leave out, instead of the world average.

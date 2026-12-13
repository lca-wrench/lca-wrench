# Data for regionalized assessment

LCA Wrench bundles none of these data. Start → **Impact methods → Download open data …** downloads them from where they
are published when you ask, one by one or all missing ones in turn (**Download and load all missing**, the layer
first; one that fails is said and the next one still comes), checks each file against the size and checksum the
repository publishes (AWARE 1.2: those of the file WULCA serves), and loads it as a file you chose would be: the methods go into the open project, into other
projects with **Add the … methods to this project**. Nothing is sent but the request for each file, with a fixed
User-Agent naming the application. The others are listed in the same dialog with a link and loaded from your own copy.
Code: `lca_wrench/opendata.py` (the files, their addresses and checksums), tests: `tests/test_opendata.py`.

How each kind of factor is applied (a process's point, its country, a region's countries) is described in
[regional-factors.md](regional-factors.md).

## Sources

| Data | Gives | Licence | Size | How |
|---|---|---|---|---|
| Universal regionalization layer: Sonderegger, Pfister, Oberschelp (2020), Mendeley Data, [doi:10.17632/8zxc3kzwxj.2](https://doi.org/10.17632/8zxc3kzwxj.2): "Regionalization shapefile.zip", "Description shapefile layer.xlsx" | the 50,626 units (country, ecoregion, watershed, marine ecoregion, fishing area) every factor by spatial unit and the map need | CC BY 4.0 | 111 MB | download in the app |
| PM health impacts per unit of the layer: Oberschelp, Pfister, Hellweg (2020), Mendeley Data, [doi:10.17632/8jnj4vzbh6.1](https://doi.org/10.17632/8jnj4vzbh6.1), "3_Aggregated_CF_tables/6_CFs_LCI-LCIA_universal_matching_polygons.csv" | three methods (average, marginal, linear effect model), PM2.5, SO2, NOx, NH3 by emission height | CC BY 4.0 | 560 MB | download in the app |
| Land use per ecoregion: Scherer, Rosa, Sun et al. (2023), version 1.0.1, Zenodo, [doi:10.5281/zenodo.20617889](https://doi.org/10.5281/zenodo.20617889): "CF_domain.csv", "CF_domain_global.csv" | four methods (average and marginal, global and regional PDF) | CC BY 4.0 | 3.2 MB | download in the app; 1.0.1 corrects the transformation factors (the factor 0.5 of equation 4 was missing in 1.0.0) |
| GLAM, the Global Impact Assessment Method: UNEP Life Cycle Initiative, beta 1.1 of 24 June 2026, Zenodo, [doi:10.5281/zenodo.20630461](https://doi.org/10.5281/zenodo.20630461): the 26 public workbooks with elementary flows | the GLAM methods of every impact category below, by country where GLAM regionalizes | CC BY 4.0 | 134 MB | download in the app; the record calls the freshwater ecotoxicity factors "under correction" and the beta "not intended to be cited" |
| AWARE 1.2 per watershed: WULCA, [download page](https://wulca-waterlca.org/what-is-aware/download-aware-factors/), "AWARE_watersheds_v12_20240531.xlsx" | the method "AWARE 1.2 · Water scarcity", and the watershed factors of EF 3.1 water use | none stated; LCA Wrench fetches it from WULCA's own server and does not redistribute it (decided on 2 December 2026) | 2.4 MB | download in the app (checked against the file WULCA has served since 3 June 2024), or your own copy with **Factors by spatial unit (CSV) …** |
| EF 3.1 characterization factors of the JRC: EF reference package 3.1, [EPLCA](https://eplca.jrc.ec.europa.eu/LCDN/developerEF.xhtml), "EF-LCIAMethod_CF(EF-v3.1).xlsx" | factors by country for EF 3.1 water use (209), land use (212), acidification and terrestrial eutrophication (36) | redistribution not stated | 30 MB | by hand, then in the result of such a method **Load country factors from the EF 3.1 file …** |
| GLAM's researcher workbooks of toxicity: "GLAM_researcher_HH_Human_Toxicity.xlsx", "GLAM_researcher_EQ_FW_Ecotoxicity.xlsx" | factors of metal ions by freshwater type (neutral, alkaline, acidic) | on request from GLAM's developers (the record's description; its files are listed in the public record) | 66 MB each | by hand, then **GLAM (Excel) …** |
| LC-IMPACT 1.3 and AWARE 2.0 per unit of the layer: the LCA Wrench site data, release 2, [GitHub](https://github.com/stephan-pfister/lca-wrench-site-data/releases/tag/v2), "lca-wrench-site-data-2.zip". Read from it: LC-IMPACT 1.3, Verones et al. (2020), data [doi:10.5281/zenodo.6200606](https://doi.org/10.5281/zenodo.6200606); AWARE 2.0, Seitfudem et al. (2025), data [doi:10.5281/zenodo.15133241](https://doi.org/10.5281/zenodo.15133241); on the layer above | 17 methods: LC-IMPACT land stress, acidification, freshwater and marine eutrophication, particulate matter, ozone formation, water consumption, human toxicity and freshwater ecotoxicity by sub-continental zone; AWARE 2.0 for unspecified, agricultural and non-agricultural use; each with its own country factors | CC BY 4.0 (what is read) | 38.8 MB | download in the app; the zip also holds AWARE 1.2 (WULCA states no licence) and GLAM V1.0.2024.10 factors (no licence stated in that release), the layer's polygons and a base map: not read, not kept. `scripts/slim_site_data.py` builds a 6.4 MB zip of only what is read (not published) |

Three of GLAM's public workbooks have no factors on EF 3.1 elementary flows and give no method here: aquatic
microplastics, nutrition and the work environment.

## By impact category

What makes a category's result depend on where the processes are, and which data give it. "Point" means a process
with coordinates (set on the map) gets the factor of its unit; without coordinates, its country gets the mean over
its units, a region the mean of its countries ([regional-factors.md](regional-factors.md)).

| Impact category | Regionalized by | Data |
|---|---|---|
| Particulate matter, human health | point (unit of the layer), country | PM per unit (Oberschelp et al.), with the layer; LC-IMPACT per unit (TM5-FASST regions) and by country; GLAM fine particulate matter by country |
| Acidification, terrestrial | point (unit of the layer), country | LC-IMPACT per unit (2.5° grid) and by country (165); GLAM terrestrial acidification (196 countries); EF 3.1 by the JRC's workbook (36 European countries) |
| Eutrophication, terrestrial | country | EF 3.1 by the JRC's workbook (36 European countries) |
| Eutrophication, freshwater | point (unit of the layer), country | LC-IMPACT per unit (freshwater ecoregions) and by country; GLAM freshwater eutrophication by country |
| Eutrophication, marine | point (unit of the layer), country | LC-IMPACT per unit (river basins) and by country; GLAM marine eutrophication by country |
| Water use, water scarcity | point (watershed, unit), country | AWARE 1.2 per watershed, with the layer; AWARE 2.0 per unit, by country, ecoinvent region and part of a country; LC-IMPACT water consumption (ecosystems; human health) per unit and by country; EF 3.1 by the JRC's workbook (209 countries); GLAM water scarcity (human health) and water consumption (ecosystems) by country |
| Land use, biodiversity | point (ecoregion), country | Scherer et al. per ecoregion, with the layer; LC-IMPACT land stress per ecoregion and by country (194); GLAM land use by country; EF 3.1 by the JRC's workbook (212 locations) |
| Land use, soil functions | country | GLAM erosion resistance, groundwater regeneration, mechanical and physicochemical filtration, soil organic carbon |
| Human toxicity, freshwater ecotoxicity | sub-continental zone (point, country, region); freshwater type of a process (metals) | LC-IMPACT by zone (16 sub-continental zones, 8 continents); GLAM's public workbooks (one factor per flow), with the researcher workbooks by freshwater type |
| Climate change, ionising radiation, minerals, fossils | not by place: one factor per flow | GLAM (climate change for human health and for terrestrial, freshwater and marine ecosystems, each with and without CO₂ uptake), EF 3.1 |
| Photochemical ozone formation | point (unit of the layer), country | LC-IMPACT per unit (TM5-FASST regions) and by country (human health, ecosystems) |
| Ozone depletion | not by place here | EF 3.1, other methods of the project |

Methods of other families with factors by location (Brightway rows with a location, country copies of flows) are
applied the same way; see [regional-factors.md](regional-factors.md).

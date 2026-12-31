# REX labels

`rex.json`: the 189 countries (in REX's order, with ISO 3166 alpha-2 codes) and the 163 industries of REX, the
resolved EXIOBASE, as `lca_wrench/rex.py` needs them to name the sectors of `Year_<year>_RMRIO.zip`. A sector's number
in REX's matrices is country × 163 + industry.

- Source: `Labels_RMRIO.zip` of Cabernard, L., Pfister, S. (2020): Resolved-EXIOBASE (REX). Zenodo,
  https://doi.org/10.5281/zenodo.3993659, CC BY 4.0. Paper: Cabernard & Pfister (2021), Sci Total Environ 755, 142587,
  https://doi.org/10.1016/j.scitotenv.2020.142587.
- Changes: the industry names without the quotation marks of the original; ISO codes added by LCA Wrench (matched by
  name; by hand: UK GB, Russia RU, Turkey TR, Brunei BN, Macao SAR MO, Antigua AG, TFYR Macedonia MK, Cape Verde CV,
  Cote dIvoire CI, DR Congo CD, Swaziland SZ, Gaza Strip PS, UAE AE, and the former codes AN for the Netherlands
  Antilles and SU for the former USSR).
- The industry names are EXIOBASE's industries (with their NACE codes), so the sector matching of
  `data/sectors` applies to REX as well.

`rex3.json`: the same 189 countries and 163 industries in the order of REX3 (Resolved EXIOBASE version 3), as
`lca_wrench/rex.py` needs them to name the sectors of `REX3_<year>.zip`. REX3 orders both differently from REX (the
former USSR is the 77th country; 39 industries change places).

- Source: `REX3_Labels.zip` of Cabernard, L., Pfister, S.: Resolved Exiobase version 3 (REX3). Zenodo,
  https://doi.org/10.5281/zenodo.10354283, CC BY 4.0.
- Changes: the industry names without the quotation marks of the original; the ISO codes as in `rex.json`.

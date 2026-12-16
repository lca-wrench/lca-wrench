# Link tables for HESTIA

A link table puts the prepared HESTIA file (`hestia.py`, `docs/data.md`) onto another background database that the user
has, instead of BAFU 2026: "Add a database → HESTIA", "Link to". It holds codes and factors only: no data of the
target database (no names, amounts or results of its datasets).

## links-ecoinvent-3.13-cutoff.json

For the prepared file `hestia-2026-04-30.json.gz` (sha256 `996cfcf100610f0cbfdf81500dfd67cc73310282c401762bb8ca5d67fbf8d7b3`),
onto ecoinvent 3.13 cut-off as Brightway imports it (databases `ecoinvent-3.13-cutoff` and `ecoinvent-3.13-biosphere`).

- `inputs`: for each BAFU 2026 dataset the file links to (by its code), the factor from its unit to the target's, and
  for each HESTIA location the code of the target dataset. That is the dataset of the HESTIA country itself, else of
  the smallest region around it that has the product, else RoW, else GLO. 67 BAFU datasets, 812 links (80 to the
  country, 220 to a region, 346 to RoW, 166 to GLO).
- `flows`: for each EF 3.1 flow (by UUID), the target's elementary flow (by UUID), 670 of the file's 730. Found by
  the flow mapping ecoinvent 3.11 ↔ EF 3.1 (`../flowmaps`, same unit only; water from the ground as "Water, well, in
  ground", not as fossil groundwater), else by CAS number and compartment, else by name (particulate matter
  < 2.5 µm), else as the same substance (by CAS number or name, which differ between the lists) in the same
  compartment, else in the target's unspecified compartment of that medium (air, water or soil).
- `unlinked_flows`: the other 60, 23 substances that ecoinvent's list of elementary flows does not have in that
  compartment: pesticides, co-formulants and fertiliser salts (metiram, pyridine, nicotine, dicyandiamide …). They
  carry 7% of the file's emission exchanges. The import leaves them out and counts them.
- `also` (with `also_note`): flows booked once more as other flows of the target, times a factor, with a comment on
  each added exchange. Here: the on-farm water, see below. 591 exchanges of the file, 1,182 added.

## links-ecoinvent-3.13-cutoff-original.json

The same for `hestia-2026-04-30-original.json.gz` (sha256 `654768f514af39dd1c21d49a4651a6bf0d37a608dbd27f137a623a6e0f2dd6c3`),
the variant with the on-farm emissions as HESTIA reports them: the same `inputs` and `also`, and one more flow, the N
lost with eroded soil ("Nitrogen, Total (excluding N2)" to fresh water): 671 of its 731 EF 3.1 flows, the same 60 left
out.

## On-farm water: 60 % evaporated, 40 % returned (an assumption)

HESTIA's irrigation water is water taken: in the file, EF 3.1 resource flows ("Water", "Ground Water", "river water",
"lake water"). EF 3.1 counts water taken as water used: on BAFU 2026, a cubic metre taken counts fully in "Water
use". ecoinvent books water use by its water balance instead: what is taken comes back as water to air (evaporated),
water to water (returned) or water in products, and its water use methods (EF 3.1, AWARE) count what evaporates. The
water taken alone, linked one to one, would count as no water use at all.

So the table books each on-farm withdrawal three times: as the target's resource flow (the water taken, linked one to
one); 60 % of it as "Water" to air, unspecified (evaporated); and 40 % as "Water" to the water body it came from
(river and lake water to surface water, ground water to ground water, unspecified water to water, unspecified).
The 60 % is an assumption of the authors (S. Pfister, 2026-12-11) for irrigation, not a figure of HESTIA: the share
of water taken that a crop and the soil evaporate. With it, water use counts 60 % of the on-farm water where EF 3.1 on
BAFU 2026 counts all of it; a method that counts water taken minus water returned arrives at the same 60 %. The added
exchanges carry the comment "evaporated share of the water taken (60%, assumed)" or "returned share … (40%, assumed)",
and the database's `changes` name the assumption (`also_note`). To use another share, make the table again with
another `EVAPORATED` (the authors' script; the factors are 0.6 and 0.4 in `also`).

The choices were made by the authors with their licensed copy of ecoinvent 3.13. Fertilisers go to the nutrient
supply per kg N, P2O5 or K2O, BAFU's electricity supply mix to low voltage (what a farm draws), and natural gas from
MJ to m3 at 36 MJ/m3 (the target's net heating value). The other inputs go to the same material or fuel, at factor 1:
BAFU's "50% in H2O" and "85% in H2O" chemicals are per kg pure substance, as the target's "without water" products. A table with the names of
the chosen datasets, for checking them, stays with the authors, as ecoinvent's names and data are not published here.

Licence: CC BY 4.0. The `flows` part follows the flow mapping by Chris Mutel and the UNEP Economy Division GLAD
mapping task force (randonneur_data, CC BY 4.0); attribution as in `../flowmaps/README.md`.

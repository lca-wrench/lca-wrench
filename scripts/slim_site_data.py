"""Build a slim zip of the LCA Wrench site data: only what the LC-IMPACT 1.3 and AWARE 2.0 methods read.

    python scripts/slim_site_data.py lca-wrench-site-data-2.zip OUT.zip

The site data release 2 (lca-wrench-site-data-2.zip, 40.7 MB) also holds AWARE 1.2 and GLAM factors, whose licences
are not stated, the layer's polygons and a base map. The slim zip keeps the three files lca_wrench/layer_methods.py
reads, with the same names, and in them only the columns it reads (layer_methods.COLUMNS, the unit's watershed and
toxicity zone; the long-term toxicity factors; the global and country factors of these columns, the toxicity zones of
countries and regions), all from CC BY 4.0 sources: LC-IMPACT 1.3, AWARE 2.0 and the regionalization layer. Fixed
timestamps, so the same input gives the same zip; its size and SHA-256 are printed for opendata.SOURCES. The app reads
the slim zip as it reads the full one. Nothing is published by this script.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lca_wrench import layer_methods as lm  # noqa: E402

README = """# LCA Wrench site data for LC-IMPACT 1.3 and AWARE 2.0 (slim)

Characterization factors per unit of the universal regionalization layer, for LCA Wrench's methods LC-IMPACT 1.3 and
AWARE 2.0 (lca_wrench/layer_methods.py). Built from {source} by scripts/slim_site_data.py.

- site_factors.parquet: one row per unit (unit_id = the layer's OBJECTID): watershed, toxicity zone and the factors
- site_meta.json: each method's global factor and its own factors per country; the toxicity zones of the countries
- site_tox.parquet: LC-IMPACT 1.3 toxicity (USEtox 2.1, all effects, long-term) by substance, compartment and zone

Sources (all CC BY 4.0; cite them when you use results based on these factors):

- LC-IMPACT 1.3: Verones et al. (2020), doi:10.1111/jiec.13018, data doi:10.5281/zenodo.6200606
- AWARE 2.0: Seitfudem, Berger, Müller Schmied, Boulay (2025), doi:10.1111/jiec.70023, data doi:10.5281/zenodo.15133241
- Regionalization layer: Sonderegger, Pfister, Oberschelp (2020), Mendeley Data, doi:10.17632/8zxc3kzwxj.2
- Toxicity zones: Kounina et al. (2014), doi:10.1016/j.envint.2014.04.004 (zone borders derived for LCA Wrench)
"""


def main(src: Path, out: Path) -> None:
    import pandas as pd

    with zipfile.ZipFile(src) as z:
        names = {n.rsplit("/", 1)[-1]: n for n in z.namelist()}
        units = pd.read_parquet(io.BytesIO(z.read(names["site_factors.parquet"])),
                                columns=["unit_id", "bas34s_id", "tox_zone", *lm.COLUMNS])
        tox = pd.read_parquet(io.BytesIO(z.read(names["site_tox.parquet"])),
                              columns=["key", "name", "compartment", "zone", *lm.TOX])
        meta = json.loads(z.read(names["site_meta.json"]))
    by = meta["countries"]["by_location"]
    slim = {"globals": {c: meta["globals"][c] for c in lm.COLUMNS},
            "countries": {"by_location": {c: by.get(c, {}) for c in lm.COLUMNS}},
            "tox": meta["tox"], "version": meta.get("version"), "built": meta.get("built"),
            **{k: meta[k] for k in ("layer", "aware20") if k in meta}, "slim_of": src.name}
    tox = tox.dropna(subset=list(lm.TOX), how="all")
    stamp = (2026, 1, 1, 0, 0, 0)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in (("site_factors.parquet", units.to_parquet(index=False)),
                           ("site_meta.json", json.dumps(slim, ensure_ascii=False, sort_keys=True).encode("utf-8")),
                           ("site_tox.parquet", tox.to_parquet(index=False)),
                           ("README.md", README.format(source=src.name).encode("utf-8"))):
            info = zipfile.ZipInfo(name, stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    data = out.read_bytes()
    print(json.dumps({"file": str(out), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]), Path(sys.argv[2]))

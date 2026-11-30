"""Spatial units for factors by location: the universal regionalization layer.

Sonderegger, Pfister and Oberschelp (2020), "Layer for regionalized LCA data (LCI) and characterization factors
(LCIA)", Mendeley Data v2, doi 10.17632/8zxc3kzwxj.2, CC BY 4.0. The layer is the intersection of six maps:
countries (Natural Earth admin 0 subunits), WWF terrestrial ecoregions, Natural Earth urban areas, the WaterGAP
watersheds of AWARE (BAS34S_ID), WWF marine ecoregions and FAO fishing areas: 50,626 units, each inside one country,
one ecoregion, one watershed and so on. A factor given for any of these maps can thus be looked up for a unit, and
averaged over a country by area.

The user loads their own copy, two files of the dataset: "Regionalization shapefile.zip" (the polygons) and
"Description shapefile layer.xlsx" (country codes, ecoregion codes and fishing area codes behind the shapefile's ids).
LCA Wrench keeps a compact index next to lca-wrench.json, never in a project, and bundles none of it (about 100 MB).
No GIS library: the shapefile is read here (polygons in WGS84), a point is placed by bounding box and ray casting,
a unit's area is the area of its polygons on the sphere.

Levels, finest first, and their ids: "unit" (the layer's OBJECTID), "watershed" (BAS34S_ID), "ecoregion" (WWF
eco_code, e.g. PA0445), "marine" (WWF marine ECO_CODE), "fishing" (FAO F_CODE, e.g. 27.4.a), "country" (ISO 3166
alpha-2). A Brightway method names them in rows ``(flow, factor, (geocollection, id))``; LEVEL_NAMES lists the
geocollection names understood (bw2regional's "ecoregions", "watersheds", "world" among them).
"""

from __future__ import annotations

import datetime
import gzip
import hashlib
import io
import json
import struct
import threading
import zipfile
from pathlib import Path

import numpy as np

from .i18n import _

MAX_BYTES = 400 * 1024 * 1024  # the shapefile zip is about 100 MB, the whole dataset as one zip about 120 MB
SHEET = "Additional info for layers"
SOURCE = "Sonderegger, Pfister, Oberschelp (2020), Mendeley Data, doi 10.17632/8zxc3kzwxj.2, CC BY 4.0"
LEVELS = ("unit", "watershed", "ecoregion", "marine", "fishing", "country")
# names of the levels in method rows (bw2regional geocollections) and in files, lower case
LEVEL_NAMES = {
    "unit": "unit", "units": "unit", "universal": "unit", "universal layer": "unit", "regionalization layer": "unit",
    "watershed": "watershed", "watersheds": "watershed", "basin": "watershed", "basins": "watershed",
    "bas34s_id": "watershed", "watergap": "watershed",
    "ecoregion": "ecoregion", "ecoregions": "ecoregion", "terrestrial ecoregions": "ecoregion", "eco_code": "ecoregion",
    "marine": "marine", "marine ecoregion": "marine", "marine ecoregions": "marine", "meow": "marine",
    "fishing": "fishing", "fishing area": "fishing", "fishing areas": "fishing", "fao": "fishing", "fao areas": "fishing",
    "country": "country", "countries": "country", "world": "country",
}
EARTH_RADIUS_KM = 6371.0088

# Natural Earth's three-letter codes (ADM0_A3, GU_A3) to ISO 3166 alpha-2. Mostly ISO alpha-3; Natural Earth's own
# codes for parts of a country (ENG, FXX, NLY …) and for disputed areas are added by hand. Areas without a country of
# their own (Spratly Islands, Bajo Nuevo, Siachen …) are left out: their units have no country.
_A3 = dict((p[:3], p[3:]) for p in """
ABWAW ACAAG ACBAG AFGAF AGOAO AIAAI ALBAL ALDAX ANDAD AREAE ARGAR ARMAM ASMAS ATAAQ ATCAU ATFTF ATGAG AUSAU AUTAT
AZEAZ BCRBE BDIBI BELBE BENBJ BFABF BFRBE BGDBD BGRBG BHBBA BHFBA BHRBH BHSBS BIHBA BISBA BLMBL BLRBY BLZBZ BMUBM
BOLBO BQIUM BRABR BRBBB BRNBN BTNBT BVTBV BWABW BWRBE CAFCF CANCA CCKCC CHECH CHLCL CHNCN CIVCI CMRCM CNMCY CODCD
COGCG COKCK COLCO COMKM CPVCV CRICR CSIAU CUBCU CUWCW CXRCX CYMKY CYNCY CYPCY CZECZ DEUDE DJIDJ DMADM DNKDK DOMDO
DQIUM DZADZ ECUEC EGYEG ENGGB ERIER ESBCY ESPES ESTEE ETHET FINFI FJIFJ FLKFK FQIUM FRAFR FROFO FSMFM FXXFR GABGA
GAZPS GBRGB GEAGE GEGGE GEOGE GGYGG GHAGH GIBGI GINGN GLPGP GMBGM GNBGW GNQGQ GRCGR GRDGD GRLGL GTMGT GUFGF GUMGU
GUYGY HKGHK HMDHM HNDHN HQIUM HRVHR HTIHT HUNHU IDNID IMNIM INDIN IOAAU IOTIO IRKIQ IRLIE IRNIR IRQIQ IRRIQ ISLIS
ISRIL ITAIT JAMJM JEYJE JORJO JPNJP JQIUM KABKZ KAZKZ KENKE KGZKG KHMKH KIRKI KNAKN KNXKR KNZKP KORKR KOSXK KQIUM
KWTKW LAOLA LBNLB LBRLR LBYLY LCALC LIELI LKALK LQIUM LSOLS LTULT LUXLU LVALV MACMO MAFMF MARMA MCOMC MDAMD MDGMG
MDVMV MEXMX MHLMH MKDMK MLIML MLTMT MMRMM MNEME MNGMN MNPMP MOZMZ MQIUM MRTMR MSRMS MTQMQ MUSMU MWIMW MYSMY MYTYT
NAMNA NCLNC NERNE NFKNF NGANG NICNI NIRGB NIUNU NJMSJ NLDNL NLXNL NLYBQ NORNO NOWNO NPLNP NRUNR NSVSJ NZLNZ OMNOM
PAKPK PANPA PAZPT PCNPN PERPE PHLPH PLWPW PMDPT PNBPG PNGPG PNXPG POLPL PRIPR PRKKP PRTPT PRXPT PRYPY PSXPS PYFPF
QATQA REURE ROURO RUSRU RWARW SAHEH SAUSA SCTGB SDNSD SDSSS SENSN SGPSG SGSGS SHNSH SLBSB SLESL SLVSV SMRSM SOLSO
SOMSO SOPSO SOXSO SPMPM SRBRS SRSRS SRVRS STPST SURSR SVKSK SVNSI SWESE SWZSZ SXMSX SYCSC SYRSY SYUSY SYXSY TCATC
TCDTD TGOTG THATH TJKTJ TKLTK TKMTM TLSTL TONTO TTOTT TUNTN TURTR TUVTV TWNTW TZATZ TZZTZ UGAUG UKRUA UMIUM URYUY
USAUS USGCU UZBUZ VATVA VCTVC VENVE VGBVG VIRVI VNMVN VUTVU WEBPS WLFWF WLSGB WQIUM WSBCY WSMWS YEMYE ZAFZA ZMBZM
ZWEZW""".split())
_SUBUNITS = {"RUC": "UA"}  # Crimea: Natural Earth 4.1 draws it as a subunit of Russia; ISO 3166-2 lists it as UA-43

_lock = threading.RLock()
_cache: dict = {}  # "layer" -> (stamp, Layer)


def iso2(adm0: str | None, geounit: str | None, subunit: str | None = None) -> str:
    """The ISO alpha-2 code of a Natural Earth admin 0 subunit; "" for an area without a country of its own."""
    if subunit and subunit in _SUBUNITS:
        return _SUBUNITS[subunit]
    return _A3.get(geounit or "") or _A3.get(adm0 or "") or ""


def level_of(name) -> str | None:
    """The level a geocollection name (bw2regional) or a file's column names: "watersheds" -> "watershed"."""
    return LEVEL_NAMES.get(str(name or "").strip().lower())


def normal_id(level: str, value) -> str | None:
    """An id of a level as the layer writes it: watershed 51793.0 -> "51793", ecoregion "pa0445" -> "PA0445"."""
    if value is None:
        return None
    if isinstance(value, float):
        if value != value:  # NaN
            return None
        value = int(value) if value.is_integer() else value
    s = str(value).strip()
    if not s:
        return None
    if level in ("watershed", "marine", "unit"):
        try:
            return str(int(float(s)))
        except ValueError:
            return s
    return s.upper() if level in ("ecoregion", "country") else s


# ---------- reading the dataset's files ----------

def _dbf(buf: bytes) -> dict[str, list]:
    """The columns of a dBASE table, numbers as float (NaN when blank), text as str."""
    n, hlen, rlen = struct.unpack("<IHH", buf[4:12])
    fields = []
    pos = 32
    while pos < hlen - 1 and buf[pos] != 0x0D:
        name = buf[pos:pos + 11].split(b"\0")[0].decode("latin-1")
        fields.append((name, chr(buf[pos + 11]), buf[pos + 16]))
        pos += 32
    rows = np.frombuffer(buf, dtype=np.uint8, count=n * rlen, offset=hlen).reshape(n, rlen)
    out: dict[str, list] = {}
    off = 1  # each record starts with its deletion flag
    for name, typ, size in fields:
        raw = rows[:, off:off + size].tobytes()
        vals = [raw[i:i + size].strip() for i in range(0, n * size, size)]
        if typ in "NFI":
            out[name] = [float(v) if v and v not in (b"*", b"-") else float("nan") for v in vals]
        else:
            out[name] = [v.decode("latin-1") for v in vals]
        off += size
    return out


def _shp(buf: bytes):
    """Polygons of a shapefile: bbox (n, 4), ring offsets per unit (n + 1), point offsets per ring (r + 1), x, y."""
    if len(buf) < 100 or struct.unpack(">i", buf[:4])[0] != 9994:
        raise ValueError(_("Die Datei .shp ist kein Shapefile."))
    end = min(len(buf), struct.unpack(">i", buf[24:28])[0] * 2)
    boxes, unit_rings, rings, xs, ys = [], [0], [0], [], []
    total = 0
    pos = 100
    while pos + 8 <= end:
        length = struct.unpack(">i", buf[pos + 4:pos + 8])[0] * 2
        c = pos + 8
        stype = struct.unpack("<i", buf[c:c + 4])[0]
        if stype == 0:  # null shape: a unit without area
            boxes.append((np.nan,) * 4)
        elif stype in (5, 15, 25):  # polygon (Z and M have the x, y part first, in the same layout)
            boxes.append(struct.unpack("<4d", buf[c + 4:c + 36]))
            nparts, npoints = struct.unpack("<2i", buf[c + 36:c + 44])
            parts = np.frombuffer(buf, "<i4", nparts, c + 44)
            pts = np.frombuffer(buf, "<f8", 2 * npoints, c + 44 + 4 * nparts)
            xs.append(pts[0::2])
            ys.append(pts[1::2])
            rings.extend((total + parts[1:]).tolist())
            rings.append(total + npoints)
            total += npoints
        else:
            raise ValueError(_("Das Shapefile enthält keine Flächen (Typ {t}).", t=stype))
        unit_rings.append(len(rings) - 1)
        pos = c + length
    x = np.concatenate(xs) if xs else np.zeros(0)
    y = np.concatenate(ys) if ys else np.zeros(0)
    return np.array(boxes, dtype=float).reshape(-1, 4), np.array(unit_rings, np.int64), np.array(rings, np.int64), x, y


def _areas(unit_rings: np.ndarray, rings: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Area of each unit in km² on a sphere: sum over its rings of R²/2 · Σ Δλ (2 + sin φ1 + sin φ2). Outer rings of a
    shapefile run clockwise (positive here), holes counter-clockwise (negative)."""
    if not len(x):
        return np.zeros(len(unit_rings) - 1)
    lon, s = np.radians(x), np.sin(np.radians(y))
    t = np.zeros(len(x))
    d = np.diff(lon)
    d = (d + np.pi) % (2 * np.pi) - np.pi  # a step across the antimeridian is a short one
    t[:-1] = d * (2 + s[:-1] + s[1:])
    t[rings[1:] - 1] = 0.0  # the last point of a ring does not lead to the next ring
    cum = np.concatenate([[0.0], np.cumsum(t)])
    per_ring = cum[rings[1:]] - cum[rings[:-1]]
    rc = np.concatenate([[0.0], np.cumsum(per_ring)])
    per_unit = rc[unit_rings[1:]] - rc[unit_rings[:-1]]
    return np.abs(per_unit) * EARTH_RADIUS_KM ** 2 / 2


def _members(z: zipfile.ZipFile, depth: int = 0):
    """(name, bytes) of the files in a zip, and of the zips inside it (the whole dataset as one download)."""
    for info in z.infolist():
        if info.is_dir():
            continue
        if info.filename.lower().endswith(".zip") and depth == 0:
            with zipfile.ZipFile(io.BytesIO(z.read(info))) as inner:
                yield from _members(inner, 1)
        else:
            yield info.filename, z


def read(data: bytes) -> dict:
    """Read one or both parts of the layer from a file: {"shapes": …} from the shapefile zip, {"description": …} from
    the description workbook, both from a zip of the whole dataset."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise ValueError(_("Das ist weder das Shapefile (zip) noch die Beschreibung (xlsx) der Schicht.")) from e
    with z:
        names = {n.lower(): n for n in z.namelist()}
        if "xl/workbook.xml" in names:
            return {"description": read_description(data)}
        out: dict = {}
        found: dict[str, tuple[str, bytes]] = {}
        for name, zz in _members(z):  # read at once: a zip inside the zip is closed after its turn
            low = name.lower()
            ext = low.rsplit(".", 1)[-1]
            if ext in ("shp", "dbf", "prj") and ext not in found:
                found[ext] = (name, zz.read(name))
            elif ext == "xlsx" and "description" in low.rsplit("/", 1)[-1]:
                out["description"] = read_description(zz.read(name))
        if "shp" in found:
            shp, dbf, prj = found["shp"], found.get("dbf"), found.get("prj")
            if not dbf or dbf[0][:-4].lower() != shp[0][:-4].lower():
                raise ValueError(_("Zum Shapefile fehlt die Tabelle .dbf."))
            if prj and "PROJCS" in prj[1].decode("latin-1", "replace"):
                raise ValueError(_("Das Shapefile ist projiziert; erwartet werden Längen und Breiten (WGS84)."))
            out["shapes"] = read_shapes(shp[1], dbf[1])
        if not out:
            raise ValueError(_("Im Zip steht kein Shapefile."))
        return out


def read_shapes(shp: bytes, dbf: bytes) -> dict:
    boxes, unit_rings, rings, x, y = _shp(shp)
    table = _dbf(dbf)
    n = len(boxes)
    need = ("FID_countr", "OBJECTID_1", "BAS34S_ID")
    if any(k not in table for k in need) or len(table[need[0]]) != n:
        raise ValueError(_("Das ist nicht das Shapefile der Regionalisierungsschicht (Spalten {cols} fehlen).",
                           cols=", ".join(need)))
    if len(x) and (np.nanmax(np.abs(x)) > 180.5 or np.nanmax(np.abs(y)) > 90.5):
        raise ValueError(_("Das Shapefile ist projiziert; erwartet werden Längen und Breiten (WGS84)."))

    def num(v) -> float:
        if isinstance(v, float):
            return v
        try:  # some ids are text columns ("51793")
            return float(v)
        except (TypeError, ValueError):
            return np.nan

    def col(name, fill=-1):
        v = np.array([num(x) for x in table.get(name) or [np.nan] * n], dtype=float)
        return np.where(np.isnan(v), fill, v).astype(np.int64)

    oid = col("OBJECTID")
    if (oid < 0).all():
        oid = np.arange(1, n + 1, dtype=np.int64)
    # "no feature" is written as 0 in most id columns, although 0 is also a feature id (Indonesia): a unit has a
    # country where it has a Natural Earth id. Ecoregions by their WWF object id (OBJECTID_1): FID_terrec gives
    # another ecoregion than the WWF id for about one unit in eight (Sydney: Southwest Australia savanna)
    ne_id = np.array([str(v).strip() not in ("", "0", "nan") for v in table.get("NE_ID") or [""] * n])
    return {"bbox": boxes, "unit_rings": unit_rings, "rings": rings, "x": x.astype(np.float32),
            "y": y.astype(np.float32), "area": _areas(unit_rings, rings, x, y), "objectid": oid,
            "fid_country": np.where(ne_id, col("FID_countr"), -1), "wwf_ecoregion": col("OBJECTID_1", 0),
            "urban": col("FID_urban_", 0) > 0, "watershed": np.maximum(col("BAS34S_ID", 0), 0),
            "marine": np.maximum(col("ECO_CODE", 0), 0), "fid_fishing": np.where(col("ID", 0) > 0, col("ID", 0), -1)}


def _text(v) -> str:
    """A name of the description workbook; some are UTF-8 read as code page 437 ("├àland" for "Åland")."""
    s = str(v or "").strip()
    if any("─" <= ch <= "╿" for ch in s):  # box-drawing characters
        try:
            return s.encode("cp437").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return s
    return s


def read_description(data: bytes) -> dict:
    """The ids behind the shapefile's: country (FID -> ISO code, name), terrestrial ecoregion (WWF object id ->
    eco_code, name),
    marine ecoregion (code -> name), fishing area (id -> F_CODE, name)."""
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 - zip, XML or openpyxl errors: not a workbook
        raise ValueError(_("Das ist keine Excel-Datei, die sich lesen lässt ({error}).", error=type(e).__name__)) from e
    try:
        if SHEET not in wb.sheetnames:
            raise ValueError(_("In der Datei fehlt das Blatt «{sheet}». Erwartet wird «Description shapefile "
                               "layer.xlsx» der Regionalisierungsschicht.", sheet=SHEET))
        rows = wb[SHEET].iter_rows(values_only=True)
        next(rows, None)  # the map each block of columns comes from
        head = [str(h).strip() if h is not None else "" for h in next(rows, ())]
        try:
            i = {k: head.index(k) for k in ("FID_ne_10m", "ADM0_A3", "GU_A3", "SU_A3", "ADMIN", "GEOUNIT", "OBJECTID", "ECO_NAME",
                                            "eco_code", "ECO_CODE", "ECOREGION", "ID_fish", "F_CODE", "NAME_EN")}
        except ValueError as e:
            raise ValueError(_("Im Blatt «{sheet}» fehlen Spalten ({error}).", sheet=SHEET, error=str(e))) from e
        countries, ecoregions, marine, fishing = {}, {}, {}, {}
        width = max(i.values()) + 1
        for r in rows:
            if len(r) < width:
                r = tuple(r) + (None,) * (width - len(r))
            fid = r[i["FID_ne_10m"]]
            if isinstance(fid, (int, float)) and fid >= 0 and int(fid) not in countries:
                code = iso2(r[i["ADM0_A3"]], r[i["GU_A3"]], r[i["SU_A3"]])
                # the country's name; a geounit with a code of its own (French Guiana, Greenland) by its own name
                name = r[i["ADMIN"]] if _A3.get(r[i["ADM0_A3"]] or "") == code else r[i["GEOUNIT"]]
                countries[int(fid)] = [code, _text(name)]
            fid = r[i["OBJECTID"]]  # the WWF object id
            if isinstance(fid, (int, float)) and fid > 0 and int(fid) not in ecoregions and r[i["eco_code"]]:
                ecoregions[int(fid)] = [str(r[i["eco_code"]]).strip().upper(), _text(r[i["ECO_NAME"]])]
            code = r[i["ECO_CODE"]]
            if isinstance(code, (int, float)) and code > 0 and int(code) not in marine:
                marine[int(code)] = _text(r[i["ECOREGION"]])
            fid = r[i["ID_fish"]]
            if isinstance(fid, (int, float)) and fid >= 0 and int(fid) not in fishing and r[i["F_CODE"]]:
                fishing[int(fid)] = [str(r[i["F_CODE"]]).strip(), _text(r[i["NAME_EN"]])]
    finally:
        wb.close()
    if not countries:
        raise ValueError(_("Im Blatt «{sheet}» stehen keine Länder.", sheet=SHEET))
    return {"countries": countries, "ecoregions": ecoregions, "marine": marine, "fishing": fishing}


# ---------- keeping the layer on this computer ----------

def folder() -> Path:
    from . import factor_files

    return factor_files.folder() / "layer"


def entry() -> dict:
    from . import registry

    return registry.load().get("layer") or {}


def ready() -> bool:
    """Both parts loaded: the units can be placed and have countries."""
    e = entry()
    return bool(e.get("shapes") and e.get("description"))


def load(data: bytes, filename: str) -> dict:
    """Read a file of the layer (the shapefile zip, the description workbook or the whole dataset) and keep it."""
    if len(data) > MAX_BYTES:
        raise ValueError(_("Die Datei ist zu gross (höchstens {n} MB).", n=MAX_BYTES // (1024 * 1024)))
    return store(read(data), filename, hashlib.sha256(data).hexdigest())


def store(parts: dict, filename: str, sha256: str = "") -> dict:
    from . import registry

    folder().mkdir(parents=True, exist_ok=True)
    today = datetime.date.today().isoformat()
    reg = registry.load()
    e = dict(reg.get("layer") or {})
    if "shapes" in parts:
        s = parts["shapes"]
        tmp = folder() / "shapes.tmp.npz"
        np.savez_compressed(tmp, **s)
        tmp.replace(folder() / "shapes.npz")
        key = np.round(np.nan_to_num(np.c_[s["bbox"], s["area"]]), 6)  # a polygon repeated at sea counts once
        first = np.unique(key, axis=0, return_index=True)[1]
        e["shapes"] = {"file": filename, "sha256": sha256, "loaded": today, "units": int(len(s["bbox"])),
                       "area_km2": float(s["area"][first].sum())}
    if "description" in parts:
        d = parts["description"]
        tmp = folder() / "description.tmp.json.gz"
        tmp.write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False).encode("utf-8")))
        tmp.replace(folder() / "description.json.gz")
        e["description"] = {"file": filename, "sha256": sha256, "loaded": today,
                            "countries": len({c for c, _n in d["countries"].values() if c}),
                            "ecoregions": len({c for c, _n in d["ecoregions"].values()})}
    reg["layer"] = e
    registry.save(reg)
    _changed()
    return info()


def unload() -> None:
    from . import registry

    reg = registry.load()
    if not reg.pop("layer", None):
        raise KeyError(_("Die Regionalisierungsschicht ist nicht geladen."))
    registry.save(reg)
    for name in ("shapes.npz", "description.json.gz"):
        (folder() / name).unlink(missing_ok=True)
    _changed()


def _changed() -> None:
    from . import engine, regional

    with _lock:
        _cache.clear()
    regional.forget()
    engine.bump_all()


def info() -> dict:
    """For the UI: what is loaded, and whether processes' coordinates are used."""
    e = entry()
    return {"ready": ready(), "shapes": e.get("shapes"), "description": e.get("description"),
            "points": points_enabled(), "source": SOURCE}


def points_enabled() -> bool:
    """Processes with coordinates get the factors of their spatial unit (default), or those of their location code."""
    from . import registry

    return registry.load().get("regional_points", True) is not False


def set_points(on: bool) -> None:
    from . import engine, registry

    reg = registry.load()
    reg["regional_points"] = bool(on)
    registry.save(reg)
    engine.bump_all()


# ---------- the layer in memory ----------

class Layer:
    """The units: polygons for placing a point, area, and the id of each level."""

    def __init__(self, s: dict, d: dict):
        self.bbox = s["bbox"]
        self.unit_rings, self.rings, self.x, self.y = s["unit_rings"], s["rings"], s["x"], s["y"]
        self.area = s["area"]
        self.objectid = s["objectid"]
        self.n = len(self.bbox)
        # identical polygons: at sea a unit repeats for each FAO level that covers it (27, 27.4, 27.4.a); counted
        # once in areas, and a point there has the ids of all of them
        key = np.round(np.nan_to_num(np.c_[self.bbox, self.area]), 6)
        _u, grp, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
        self.group = np.asarray(grp).ravel()
        self.weight = self.area / cnt[self.group]
        self.urban = s["urban"].astype(bool)
        countries = {int(k): v for k, v in d["countries"].items()}
        ecoregions = {int(k): v for k, v in d["ecoregions"].items()}
        fishing = {int(k): v for k, v in d["fishing"].items()}
        marine = {int(k): v for k, v in d["marine"].items()}
        self.names: dict[str, dict[str, str]] = {"country": {}, "ecoregion": {}, "marine": {}, "fishing": {}}
        for c, name in countries.values():
            if c:
                self.names["country"].setdefault(c, name)
        for c, name in ecoregions.values():
            self.names["ecoregion"].setdefault(c, name)
        for c, name in fishing.values():
            self.names["fishing"].setdefault(c, name)
        for c, name in marine.items():
            self.names["marine"][str(c)] = name
        ids = {
            "unit": [str(int(v)) for v in s["objectid"]],
            "country": [countries.get(int(f), ("",))[0] for f in s["fid_country"]],
            "ecoregion": [ecoregions.get(int(f), ("",))[0] for f in s["wwf_ecoregion"]],
            "watershed": [str(int(v)) if v > 0 else "" for v in s["watershed"]],
            "marine": [str(int(v)) if v > 0 else "" for v in s["marine"]],
            "fishing": [fishing.get(int(f), ("",))[0] for f in s["fid_fishing"]],
        }
        self.levels: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for level, per_unit in ids.items():
            arr = np.array(per_unit, dtype=object)
            uniq, inv = np.unique(arr.astype(str), return_inverse=True)
            if len(uniq) and uniq[0] == "":  # no id: index -1
                inv = inv - 1
                uniq = uniq[1:]
            self.levels[level] = (uniq, inv.astype(np.int64))
        self._lookup: dict[str, dict[str, int]] = {}

    def unit_at(self, lat: float, lon: float) -> int:
        """Index of the unit at a point (WGS84), -1 outside every unit."""
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return -1
        b = self.bbox
        cand = np.flatnonzero((b[:, 0] <= lon) & (lon <= b[:, 2]) & (b[:, 1] <= lat) & (lat <= b[:, 3]))
        if len(cand) > 1:  # smallest first: a small unit inside a large one's box is the likelier answer
            cand = cand[np.argsort((b[cand, 2] - b[cand, 0]) * (b[cand, 3] - b[cand, 1]), kind="stable")]
        for u in cand:
            if self._inside(int(u), lat, lon):
                return int(u)
        return -1

    def _inside(self, u: int, lat: float, lon: float) -> bool:
        """Even-odd rule over all rings of the unit (holes included)."""
        r0, r1 = self.unit_rings[u], self.unit_rings[u + 1]
        s, e = self.rings[r0], self.rings[r1]
        if e - s < 3:
            return False
        px = self.x[s:e].astype(float)
        py = self.y[s:e].astype(float)
        x1, y1, x2, y2 = px[:-1], py[:-1], px[1:], py[1:]
        valid = np.ones(len(x1), dtype=bool)
        valid[self.rings[r0 + 1:r1] - s - 1] = False  # no segment from one ring's end to the next ring's start
        cross = valid & ((y1 > lat) != (y2 > lat))
        if not cross.any():
            return False
        xc = x1[cross] + (lat - y1[cross]) * (x2[cross] - x1[cross]) / (y2[cross] - y1[cross])
        return int(np.count_nonzero(lon < xc)) % 2 == 1

    def id(self, level: str, u: int) -> str | None:
        uniq, inv = self.levels[level]
        k = int(inv[u]) if 0 <= u < self.n else -1
        return str(uniq[k]) if k >= 0 else None

    def ids_at(self, level: str, u: int) -> list[str]:
        """The ids of a level at the unit's polygon, finest first: several where the polygon repeats (FAO areas)."""
        if not 0 <= u < self.n:
            return []
        same = np.flatnonzero(self.group == self.group[u])
        ids = {self.id(level, int(m)) for m in same} - {None}
        return sorted(ids, key=lambda i: (-len(i), i))

    def units_of(self, level: str, value: str) -> np.ndarray:
        """The units whose id at a level is `value`."""
        uniq, inv = self.levels[level]
        look = self._lookup.setdefault(level, {str(v): k for k, v in enumerate(uniq)})
        k = look.get(value)
        return np.flatnonzero(inv == k) if k is not None else np.zeros(0, dtype=np.int64)

    def describe(self, u: int) -> dict | None:
        """Everything the layer says about a unit, for the UI and the picker."""
        if not 0 <= u < self.n:
            return None
        out = {"unit": self.id("unit", u), "area_km2": float(self.area[u]), "urban": bool(self.urban[u])}
        for level in ("country", "ecoregion", "watershed", "marine", "fishing"):
            v = self.id(level, u)
            out[level] = v
            if v and level in self.names:
                out[level + "_name"] = self.names[level].get(v)
        return out

    def means(self, level: str, values: dict[str, float], normal: float) -> dict[str, float]:
        """Area-weighted mean of the factors over each country's units: {country: mean}. A unit without a factor
        at this level counts with the normal factor; countries without any unit that has one are left out."""
        if hasattr(values, "at"):  # factors by unit as an array over the OBJECTIDs (unit_tables.UnitArray)
            per_unit = values.at(self.objectid)
        else:
            uniq, inv = self.levels[level]
            v = np.array([values.get(str(i), np.nan) for i in uniq], dtype=float) if len(uniq) else np.zeros(0)
            per_unit = np.full(self.n, np.nan)
            has = inv >= 0
            per_unit[has] = v[inv[has]]
        known = ~np.isnan(per_unit)
        cuniq, cinv = self.levels["country"]
        ok = cinv >= 0
        k = len(cuniq)
        w = self.weight
        ids_weight = getattr(values, "weights", None)
        if ids_weight is not None and level in self.levels:  # e.g. AWARE: each watershed's consumption, by area
            uniq, inv = self.levels[level]
            has = inv >= 0
            wv = np.array([ids_weight.get(str(i), 0.0) for i in uniq], dtype=float)
            area = np.bincount(inv[has], weights=self.weight[has], minlength=len(uniq))
            w2 = np.zeros(self.n)
            w2[has] = wv[inv[has]] * self.weight[has] / np.where(area[inv[has]] > 0, area[inv[has]], 1.0)
            by_country = np.bincount(cinv[ok], weights=w2[ok], minlength=k)
            w = np.where(by_country[np.maximum(cinv, 0)] > 0, w2, self.weight)  # a country without any: by area
        total = np.bincount(cinv[ok], weights=w[ok], minlength=k)
        weighted = np.bincount(cinv[ok], weights=(np.where(known, per_unit, normal) * w)[ok], minlength=k)
        some = np.bincount(cinv[ok & known], minlength=k) > 0
        return {str(cuniq[j]): float(weighted[j] / total[j]) for j in np.flatnonzero(some & (total > 0))}


def layer() -> Layer | None:
    """The loaded layer, read once (a few seconds); None until both parts are loaded."""
    e = entry()
    if not (e.get("shapes") and e.get("description")):
        return None
    try:
        stamp = tuple((folder() / n).stat().st_mtime_ns for n in ("shapes.npz", "description.json.gz"))
    except OSError:
        return None  # the registry names files that are gone
    with _lock:
        hit = _cache.get("layer")
        if hit and hit[0] == stamp:
            return hit[1]
        with np.load(folder() / "shapes.npz", allow_pickle=False) as z:
            s = {k: z[k] for k in z.files}
        d = json.loads(gzip.decompress((folder() / "description.json.gz").read_bytes()))
        L = Layer(s, d)
        _cache["layer"] = (stamp, L)
        return L


def unit_at(lat: float, lon: float) -> dict | None:
    """What the layer says about the unit at a point; None without a layer or outside every unit."""
    L = layer()
    if L is None:
        return None
    return L.describe(L.unit_at(float(lat), float(lon)))


# ---------- a map of the layer, for picking a place ----------

def map_view(west: float, south: float, east: float, north: float, width: int, height: int) -> dict | None:
    """The land units of the layer in a view, as SVG paths in pixels (x to the east from `west`, y to the south from
    `north`), one path per country, points closer than a pixel merged; units smaller than half a pixel left out.
    None without the layer. Equirectangular, as the coordinates are stored."""
    L = layer()
    if L is None:
        return None
    width, height = int(min(max(width, 50), 2400)), int(min(max(height, 50), 2400))
    west, east = max(-180.0, min(west, east)), min(180.0, max(west, east))
    south, north = max(-90.0, min(south, north)), min(90.0, max(south, north))
    if east - west < 1e-6 or north - south < 1e-6:
        return None
    key = ("map", round(west, 6), round(south, 6), round(east, 6), round(north, 6), width, height)
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] is L:
            return hit[1]
    sx, sy = width / (east - west), height / (north - south)
    # coarser where much is shown: the whole world on a 3-pixel grid, a country on the pixel grid
    grid = 3 if east - west > 90 else 2 if east - west > 20 else 1
    b = L.bbox
    cuniq, cinv = L.levels["country"]
    sel = np.flatnonzero((b[:, 2] >= west) & (b[:, 0] <= east) & (b[:, 3] >= south) & (b[:, 1] <= north) & (cinv >= 0))
    size = np.maximum((b[sel, 2] - b[sel, 0]) * sx, (b[sel, 3] - b[sel, 1]) * sy)
    sel = sel[size >= 0.5 * grid]
    paths: dict[str, list[str]] = {}
    if len(sel):
        r0, r1 = L.unit_rings[sel], L.unit_rings[sel + 1]
        nr = r1 - r0
        rings = np.repeat(r0 - np.concatenate([[0], np.cumsum(nr)[:-1]]), nr) + np.arange(int(nr.sum()))
        unit_of_ring = np.repeat(sel, nr)
        starts, ends = L.rings[rings], L.rings[rings + 1]
        lengths = ends - starts
        idx = np.repeat(starts - np.concatenate([[0], np.cumsum(lengths)[:-1]]), lengths) + np.arange(int(lengths.sum()))
        ring_of = np.repeat(np.arange(len(rings)), lengths)
        px = (np.round((L.x[idx].astype(float) - west) * sx / grid) * grid).astype(np.int64)
        py = (np.round((north - L.y[idx].astype(float)) * sy / grid) * grid).astype(np.int64)
        keep = np.ones(len(idx), dtype=bool)
        keep[1:] = (px[1:] != px[:-1]) | (py[1:] != py[:-1]) | (ring_of[1:] != ring_of[:-1])
        px, py, ring_of = px[keep], py[keep], ring_of[keep]
        counts = np.bincount(ring_of, minlength=len(rings))
        bounds = np.concatenate([[0], np.cumsum(counts)])
        for r in np.flatnonzero(counts >= 3):
            a, z = bounds[r], bounds[r + 1]
            pts = "L".join(f"{x} {y}" for x, y in zip(px[a:z].tolist(), py[a:z].tolist()))
            paths.setdefault(str(cuniq[cinv[unit_of_ring[r]]]), []).append(f"M{pts}Z")
    out = {"view": [west, south, east, north], "size": [width, height],
           "countries": [{"code": c, "d": "".join(p)} for c, p in sorted(paths.items())]}
    with _lock:
        for k in [k for k in _cache if isinstance(k, tuple) and k[:1] == ("map",)][:-50]:
            del _cache[k]  # keep the last views only
        _cache[key] = (L, out)
    return out


def outline(u: int, limit: int = 4000) -> list[list[list[float]]]:
    """The rings of a unit as [[lon, lat], …], thinned to at most `limit` points."""
    L = layer()
    if L is None or not 0 <= u < L.n:
        return []
    r0, r1 = L.unit_rings[u], L.unit_rings[u + 1]
    total = int(L.rings[r1] - L.rings[r0])
    step = max(1, -(-total // limit))
    out = []
    for r in range(r0, r1):
        s, e = L.rings[r], L.rings[r + 1]
        xs, ys = L.x[s:e:step].astype(float), L.y[s:e:step].astype(float)
        if len(xs) >= 3:
            out.append([[round(x, 5), round(y, 5)] for x, y in zip(xs.tolist(), ys.tolist())])
    return out


def bounds_of(country: str) -> list[float] | None:
    """[west, south, east, north] of a country's units (the mainland and islands alike)."""
    L = layer()
    if L is None:
        return None
    units = L.units_of("country", country)
    if not len(units):
        return None
    b = L.bbox[units]
    return [float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 2].max()), float(b[:, 3].max())]

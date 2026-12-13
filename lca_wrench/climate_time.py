"""Climate over time: greenhouse gases in the year they happen, characterized dynamically.

A static result adds every emission up as if it happened at once and weighs it with a fixed factor (GWP100). Here the
emissions keep their year, and the IPCC AR6 functions of the package dynamic_characterization (the radiative forcing
of a pulse of each gas in every year after it) are applied to them (Levasseur et al. 2010, doi 10.1021/es9030003).

- Timing only in the models: an exchange of an own model can have a delay and a spread in whole years after the
  process that has it (engine.exchange_timing), e.g. a use phase spread over 20 years, the end of life after 50. A
  model that another one uses happens when that one needs it, so timings add up along the models.
- The models are solved year by year. With F_d the part of their technosphere matrix that happens d years after its
  process (F_0: production and everything without a timing):  F_0 x_t = f δ_t − Σ_{d≥1} F_d x_{t−d}.
- Background data count in the year of the purchase: purchases p_t = f_b δ_t − Σ_d A_bf,d x_{t−d}, and the greenhouse
  gases of one unit of each purchased product come from the factorized background (Background.cumulative_inventory,
  one solve per product, kept). No new matrix, nothing factorized again.
- e_g(t): emissions of gas g in year t; r_g(k): forcing of 1 kg of it in the k-th year after its emission
  [W yr m⁻², adding up to its AGWP]. Radiative forcing RF(t) = Σ_g Σ_s e_g(s) r_g(t − s), each emission followed for
  the time horizon H; cumulative forcing is its running sum.
- Dynamic GWP with a fixed end year (Levasseur: the end year is H years after the functional unit, a later emission
  is followed for fewer years): Σ_g Σ_s e_g(s) AGWP_g(H − s) / AGWP_CO2(H). With the horizon per emission it is
  Σ_g e_g AGWP_g(H) / AGWP_CO2(H), AR6's GWP_H, where the timing does not matter.

Which flows are greenhouse gases: those with a factor in the chosen (static) climate method, matched to a gas by
dynamic_characterization (CAS number, else exact name), completed here for the names of BAFU and EF 3.1 (see
_override). tests/test_climate_time.py checks the numbers against dynamic_characterization.characterize.
"""

from __future__ import annotations

import re
import time
from collections import namedtuple
from functools import lru_cache

import numpy as np
from bw2data.backends.schema import ActivityDataset as AD
from dynamic_characterization.ar6_dispatch import build_functions, classify_flow
from dynamic_characterization.ipcc_ar6 import gases
from dynamic_characterization.ipcc_ar6.radiative_forcing import characterize_co2
from dynamic_characterization.options import CharacterizationOptions
from loguru import logger
from scipy.sparse.linalg import splu

from . import engine
from .i18n import _

logger.disable("dynamic_characterization")  # its notes about single flows: the result lists them itself

MAX_YEARS = 1000  # the models are followed at most this many years (a loop with a delay never quite ends)
MAX_HORIZON = 500
FAMILIES = ("CO2", "CH4", "N2O", "other")

_Unit = namedtuple("_Unit", ["date", "amount", "flow", "activity"])
_UNIT = _Unit(date=None, amount=1.0, flow=None, activity=None)


class _Flow(dict):
    """A biosphere flow as dynamic_characterization reads it (node.get(...), node.id), without loading a node."""

    def __init__(self, nid: int, data: dict):
        super().__init__(data)
        self.id = nid


# ---------- which flows are which gas ----------

# names of BAFU 2025 and EF 3.1 that dynamic_characterization does not know (no CAS number, an acronym only)
_ALIASES = {
    "nitrogen fluoride": "7783-54-2",  # NF3
    "pfc-318": "115-25-3",  # octafluorocyclobutane, PFC-C-318 in AR6's table
    "carbon dioxide, land transformation": "CO2",
}


@lru_cache(maxsize=1)
def _halocarbons() -> tuple[dict, dict]:
    """AR6's halocarbons (Hodnebrog et al. 2020): {acronym: CAS}, {name: CAS}, lower case."""
    acronyms, names = {}, {}
    for cas, row in gases.halocarbon_table().items():
        if row.get("acronym"):
            acronyms.setdefault(row["acronym"].strip().lower(), cas)
        names.setdefault(row["name"].strip().lower(), cas)
    return acronyms, names


def _override(node: _Flow, species: str | None, origin: str | None) -> dict:
    """What the flow is where dynamic_characterization's own matching misses it or gets it wrong:
    a halocarbon named by its acronym ("Ethane, pentafluoro-, HFC-125", "PFC-116") or AR6's name; CO2 taken from the
    air as a resource (EF 3.1: "Resources from air", which dynamic_characterization counts as an emission); the origin
    of methane and CO from "biogenic" / "fossil" / "land use" anywhere in the name (EF 3.1 writes it in brackets)."""
    out = {}
    name = (node.get("name") or "").strip().lower()
    if species is None:
        acronyms, names = _halocarbons()
        parts = [p.strip() for p in re.split(r"[,;()]", name) if p.strip()]
        species = _ALIASES.get(name) or names.get(name) or next(
            (acronyms[p] for p in parts if p in acronyms), None)
        if species is not None:
            out["species"] = species
    if species == "CO2" and node.get("type") == "natural resource":
        out["species"] = "CO2 uptake"
    if species in ("CH4", "CO") and origin is None:
        if "biogenic" in name or "non-fossil" in name:
            out["origin"] = "non-fossil"
        elif "fossil" in name or "land use" in name or "land transformation" in name:
            out["origin"] = "fossil"
    return out


def _flows(ids) -> list[_Flow]:
    ids = [int(i) for i in ids]
    out = []
    for i in range(0, len(ids), 500):
        out += [_Flow(nid, data or {}) for nid, data in AD.select(AD.id, AD.data).where(AD.id << ids[i:i + 500]).tuples()]
    return out


_functions_cache: dict = {}


def gas_functions(flow_ids) -> tuple[dict, dict]:
    """{flow id: (function, species, origin as stated)} for the flows that are a greenhouse gas dynamic_characterization
    has a function for (IPCC AR6, with the climate-carbon feedback; the others are left out), and {flow id: flow}.
    Methane without a stated origin counts as fossil (dynamic_characterization's default)."""
    key = tuple(sorted(int(i) for i in flow_ids))
    if key not in _functions_cache:
        nodes = _flows(key)
        overrides = {}
        for n in nodes:
            c = classify_flow(n)
            o = _override(n, c.species, c.origin)
            if o:
                overrides[n.id] = o
        options = CharacterizationOptions.from_value({"flow_overrides": overrides})
        fns = build_functions(nodes, options)
        out = {}
        for n in nodes:
            if n.id in fns:
                c = classify_flow(n, options)
                out[n.id] = (fns[n.id], c.species, c.origin)
        if len(_functions_cache) > 20:
            _functions_cache.clear()
        _functions_cache[key] = (out, {n.id: n for n in nodes})
    return _functions_cache[key]


def _family(species: str | None) -> str:
    if species in ("CO2", "CO2 uptake"):
        return "CO2"
    return species if species in ("CH4", "N2O") else "other"


# ---------- the models year by year ----------

def _lags(fg: engine.Foreground) -> dict[str, dict[int, object]]:
    """Per part of the models' matrices ("ff": A_ff, "bf": A_bf, "bio": B_f) {lag: matrix}: what happens that many
    years after its process. Lag 0 is the matrix without the timed parts that happen later."""
    base = {"ff": fg.A_ff, "bf": fg.A_bf, "bio": fg.B_f}
    extra: dict[str, dict[int, list]] = {k: {} for k in base}
    for part, r, c, v, (delay, spread), _eid in fg.timed:
        e = extra[part]
        e.setdefault(0, []).append((r, c, -v))
        n = max(spread, 1)
        for k in range(n):
            e.setdefault(delay + k, []).append((r, c, v / n))
    out = {}
    for part, M in base.items():
        lagged = {0: M.tocsc()}
        for lag, entries in extra[part].items():
            add = engine._coo(entries, M.shape)
            lagged[lag] = (lagged[lag] + add).tocsc() if lag in lagged else add
        for m in lagged.values():
            m.eliminate_zeros()
        out[part] = lagged
    return out


def in_time(S: engine.System, demand: dict[int, float], rows: np.ndarray) -> dict:
    """Emissions of the biosphere rows `rows` (of S.bio_ids) year by year for `demand` in year 0.

    Returns {"E": array (len(rows), years), "activity": activity of the models per year (years × models),
    "truncated": followed for MAX_YEARS without reaching the end, "timed": ids of the timed exchanges used}."""
    fg, nb, nf = S.fg, S.nb, S.nf
    f = S.demand_vector(demand)
    f_b, f_f = f[:nb], f[nb:]
    L = _lags(fg) if nf else {"ff": {}, "bf": {}, "bio": {}}
    xs: list[np.ndarray] = []
    truncated = False
    if nf and np.any(f_f):
        fg.check()
        F0 = L["ff"][0]
        if len(L["ff"]) == 1 and fg.lu is not None:
            lu = fg.lu
        else:
            try:
                lu = splu(F0.tocsc())
            except RuntimeError:
                raise engine.ModelError(_("Mit den Zeitpunkten ist das Modell nicht lösbar: in einem Jahr heben sich "
                                          "die Produktionsmengen auf.")) from None
        later = [(d, M.tocsr()) for d, M in L["ff"].items() if d > 0]
        maxlag = max(dict(later), default=0)
        scale, t = 0.0, 0
        while True:
            rhs = f_f.copy() if t == 0 else np.zeros(nf)
            for d, M in later:
                if t >= d:
                    rhs -= M @ xs[t - d]
            x = engine.refined(lu.solve, F0, rhs) if np.any(rhs) else np.zeros(nf)
            xs.append(x)
            scale = max(scale, float(np.abs(x).max()))
            # x_{t+1} depends on the last maxlag years only: when they are (nearly) zero, nothing more happens
            if maxlag == 0 or (t + 1 >= maxlag and all(np.abs(xs[t - k]).max() <= 1e-13 * scale for k in range(maxlag))):
                break
            t += 1
            if t >= MAX_YEARS:
                truncated = True
                break
        while len(xs) > 1 and not np.any(xs[-1]):
            xs.pop()
    X = np.array(xs).T if xs else np.zeros((nf, 0))  # models × years
    T = X.shape[1]

    # purchases from the background per year (only the products that are bought at all)
    bf = {d: M.tocsr() for d, M in L["bf"].items()} if T else {}
    used = set(np.flatnonzero(f_b).tolist())
    for M in bf.values():
        used |= set(M.tocoo().row.tolist())
    used = np.array(sorted(used), dtype=np.int64)
    Tp = max(T + max(bf, default=0), 1)
    P = np.zeros((len(used), Tp))
    P[:, 0] += f_b[used]
    for d, M in bf.items():
        P[:, d:d + T] -= M[used] @ X

    # direct emissions of the models per year
    bio = {d: M.tocsr()[rows] for d, M in L["bio"].items()} if T else {}
    Tb = max(T + max(bio, default=0), 1)
    D = np.zeros((len(rows), Tb))
    for d, M in bio.items():
        D[:, d:d + T] += M @ X

    # greenhouse gases of each purchased product, from the background's factorization
    nbio_b = len(S.bg.bio_ids)
    in_bg = rows < nbio_b
    G = np.zeros((len(rows), len(used)))
    for j, r in enumerate(used):
        G[in_bg, j] = S.bg.cumulative_inventory(int(r))[rows[in_bg]]
    Te = max(Tp, Tb)
    E = np.zeros((len(rows), Te))
    E[:, :Tp] += G @ P
    E[:, :Tb] += D
    last = np.flatnonzero(np.any(E != 0, axis=0))
    E = E[:, :last[-1] + 1] if len(last) else E[:, :1]
    active = np.any(X != 0, axis=1) if T else np.zeros(nf, dtype=bool)
    timed = {eid for _part, _r, c, _v, _tm, eid in fg.timed if active[c]} if nf else set()
    return {"E": E, "activity": X.T, "truncated": truncated, "timed": timed}


# ---------- the result ----------

def _response(fn, years: int) -> np.ndarray:
    """Forcing of 1 kg in each of the `years` years after its emission [W yr m⁻²] (sums up to its AGWP)."""
    return np.asarray(fn(_UNIT._replace(date=_t0()), years).amount, dtype=np.float64)


@lru_cache(maxsize=1)
def _t0():
    import pandas as pd

    return pd.Timestamp("2000-01-01")


def calculate(S: engine.System, demand: dict[int, float], method: tuple, horizon: int = 100, fixed: bool = True,
              start_year: int | None = None) -> dict:
    """Climate over time for `demand` with the greenhouse gases of `method` (see the module text)."""
    t_start = time.perf_counter()
    horizon = int(horizon)
    if not 1 <= horizon <= MAX_HORIZON:
        raise ValueError(_("Der Zeithorizont muss zwischen 1 und {n} Jahren liegen.", n=MAX_HORIZON))
    start_year = int(start_year) if start_year is not None else time.localtime().tm_year
    c = S.cvec(method)
    rows = np.flatnonzero(c)
    flow_ids = S.bio_ids[rows]
    fns, nodes = gas_functions(flow_ids)
    r = in_time(S, demand, rows)
    E = r["E"]
    years = E.shape[1]
    total = E.sum(axis=1)
    static_by_flow = c[rows] * total
    static_by_year = c[rows] @ E

    # gases: flows with the same function (the same spec) together
    groups: dict[int, dict] = {}
    family_of_flow = []
    uncovered = []
    unknown_ch4 = set()
    for i, fid in enumerate(flow_ids):
        hit = fns.get(int(fid))
        n = nodes.get(int(fid), {})
        if hit is None:
            family_of_flow.append("other")
            if total[i]:
                uncovered.append({"name": n.get("name") or str(fid), "categories": " / ".join(n.get("categories") or ()),
                                  "amount": float(total[i]), "static": float(static_by_flow[i])})
            continue
        fn, species, origin = hit
        family_of_flow.append(_family(species))
        if species == "CH4" and origin is None and total[i]:
            unknown_ch4.add(n.get("name") or str(fid))
        label = getattr(getattr(fn, "spec", None), "name", None) or species or "?"
        g = groups.setdefault(id(fn), {"fn": fn, "label": label, "family": _family(species), "rows": [], "flows": 0})
        g["rows"].append(i)
        g["flows"] += 1

    agwp_co2 = float(_response(characterize_co2, horizon).sum())
    window = horizon if fixed else years - 1 + horizon
    forcing = {k: np.zeros(window) for k in FAMILIES}
    gas_rows = []
    gwp_fixed = gwp_emission = 0.0
    for g in groups.values():
        e = E[g["rows"]].sum(axis=0)
        amount = float(e.sum())
        if not np.any(e):
            continue
        resp = _response(g["fn"], horizon)
        cum = np.cumsum(resp)  # AGWP of 1 kg after 1, 2, … H years
        forcing[g["family"]] += np.convolve(e, resp)[:window]
        s = np.arange(min(years, horizon))
        fixed_g = float(e[s] @ cum[horizon - 1 - s]) / agwp_co2
        emission_g = amount * float(cum[-1]) / agwp_co2
        gwp_fixed += fixed_g
        gwp_emission += emission_g
        gas_rows.append({"name": g["label"], "family": g["family"], "flows": g["flows"], "amount": amount,
                         "static": float(static_by_flow[g["rows"]].sum()), "gwp": emission_g, "dynamic": fixed_g})
    gas_rows.sort(key=lambda x: -abs(x["static"]) - abs(x["gwp"]))
    uncovered.sort(key=lambda x: -abs(x["static"]))
    rf = sum(forcing.values())
    family_static = {k: np.zeros(years) for k in FAMILIES}
    for i, fam in enumerate(family_of_flow):
        family_static[fam] += c[rows[i]] * E[i]

    notes = []
    if r["truncated"]:
        notes.append(_("Die Modelle wurden {n} Jahre weit verfolgt; ein Kreislauf mit Verzögerung läuft noch weiter.",
                       n=MAX_YEARS))
    if unknown_ch4:
        notes.append(_("Ohne Angabe der Herkunft als fossiles Methan gerechnet: {names}.",
                       names=", ".join(sorted(unknown_ch4))))
    static_score = float(static_by_flow.sum())
    return {
        "method": list(method), "horizon": horizon, "fixed": bool(fixed), "start_year": start_year,
        "end_year": start_year + horizon if fixed else None,
        "years": years, "emission_years": [start_year + t for t in range(years)],
        "emissions": {k: v.tolist() for k, v in family_static.items()},  # static method factors, per year
        "emissions_total": static_by_year.tolist(),
        "forcing_years": [start_year + t for t in range(window)],
        "forcing": {k: v.tolist() for k, v in forcing.items()},  # W yr m⁻² in each year = mean W m⁻² of the year
        "forcing_total": rf.tolist(),
        "cumulative": np.cumsum(rf).tolist(),
        "agwp_co2": agwp_co2,
        "static": static_score,
        "dynamic": gwp_fixed if fixed else gwp_emission,
        "gwp_fixed": gwp_fixed, "gwp_emission": gwp_emission,
        "covered": float(sum(x["static"] for x in gas_rows)),
        "gases": gas_rows, "uncovered": uncovered[:40], "uncovered_count": len(uncovered),
        "timed": len(r["timed"]), "last_year": start_year + years - 1,
        "notes": notes, "seconds": time.perf_counter() - t_start,
    }


def is_climate_method(method: tuple) -> bool:
    """A climate method in kg CO2-eq: the dynamic GWP is compared with its result."""
    import bw2data as bd

    from . import overview

    unit = (bd.methods.get(tuple(method), {}).get("unit") or "").lower().replace(" ", "")
    return overview.topic(tuple(method)) == "climate" and "co2" in unit

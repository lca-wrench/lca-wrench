"""Finding a place by name or postcode, and the address at a point: OpenStreetMap's Nominatim, opt-in.

The search is the one part of placing a process that needs the network: the text typed and, for the address at a
point, the coordinates go to nominatim.openstreetmap.org (operated by the OpenStreetMap Foundation; data © OpenStreetMap
contributors, ODbL). Nothing else is sent: no project, no user, a fixed User-Agent naming the application, as
Nominatim's usage policy asks. It stays off until the user allows it once (registry key "geocoder"). Requests go
through LCA Wrench's server, at most one per second, and their answers are kept for the session.

Google's geocoding would need an API key with billing; Nominatim needs none.
"""

from __future__ import annotations

import threading
import time

from .i18n import _

URL = "https://nominatim.openstreetmap.org"
USER_AGENT = "LCA-Wrench (https://github.com/lca-wrench/lca-wrench)"
ATTRIBUTION = "© OpenStreetMap contributors (ODbL), Nominatim"

_lock = threading.Lock()
_cache: dict = {}
_last = [0.0]


def allowed() -> bool:
    from . import registry

    return registry.load().get("geocoder") is True


def set_allowed(on: bool) -> None:
    from . import registry

    reg = registry.load()
    reg["geocoder"] = bool(on)
    registry.save(reg)


def _get(path: str, params: dict) -> object:
    """One request to Nominatim, at most one per second, answers kept for the session."""
    import requests

    if not allowed():
        raise ValueError(_("Die Ortssuche bei OpenStreetMap ist nicht erlaubt."))
    key = (path, tuple(sorted(params.items())))
    with _lock:
        if key in _cache:
            return _cache[key]
        wait = 1.0 - (time.monotonic() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.monotonic()
    try:
        r = requests.get(f"{URL}/{path}", params={**params, "format": "jsonv2"}, timeout=12,
                         headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        r.raise_for_status()
        data = r.json()
    except Exception as e:  # noqa: BLE001 - network, HTTP or JSON errors: the search did not work
        raise ValueError(_("Die Ortssuche bei OpenStreetMap hat nicht geantwortet ({error}).", error=type(e).__name__)) from e
    with _lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[key] = data
    return data


def _address(a: dict) -> dict:
    """The parts of a Nominatim address that say where a place is."""
    a = a or {}
    place = next((a[k] for k in ("city", "town", "village", "municipality", "hamlet", "suburb") if a.get(k)), None)
    return {"place": place, "postcode": a.get("postcode"), "county": a.get("county"),
            "state": a.get("state") or a.get("region"), "country": a.get("country"),
            "country_code": (a.get("country_code") or "").upper() or None}


def search(q: str, lang: str = "en", limit: int = 8) -> list[dict]:
    """Places for a name, an address or a postcode ("8610 Uster", "Zürich", "Rotterdam port")."""
    q = (q or "").strip()
    if not q:
        return []
    rows = _get("search", {"q": q[:200], "limit": max(1, min(limit, 20)), "addressdetails": 1, "accept-language": lang})
    out = []
    for r in rows if isinstance(rows, list) else []:
        try:
            lat, lon = float(r["lat"]), float(r["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        out.append({"name": r.get("display_name") or "", "lat": lat, "lon": lon,
                    "kind": " ".join(x for x in (r.get("category") or r.get("class"), r.get("type")) if x),
                    **_address(r.get("address"))})
    return out


def reverse(lat: float, lon: float, lang: str = "en") -> dict | None:
    """The address at a point (municipality, postcode, state, country); None where there is none (at sea)."""
    r = _get("reverse", {"lat": round(float(lat), 6), "lon": round(float(lon), 6), "zoom": 14, "addressdetails": 1,
                         "accept-language": lang})
    if not isinstance(r, dict) or "error" in r:
        return None
    return {"name": r.get("display_name") or "", **_address(r.get("address"))}

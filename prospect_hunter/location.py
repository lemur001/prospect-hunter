"""Location: radius around a place, a whole state, or national (US lower 48 + DC)."""
import json
import math
import re
import time
import urllib.parse
import urllib.request

STATES = {"AL", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
          "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI",
          "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "AK", "HI"}
STATE_NAMES = {"alabama": "AL", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO",
               "connecticut": "CT", "delaware": "DE", "district of columbia": "DC", "florida": "FL", "georgia": "GA",
               "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY",
               "louisiana": "LA", "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI",
               "minnesota": "MN", "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE",
               "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
               "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR",
               "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
               "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
               "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY", "alaska": "AK", "hawaii": "HI"}
US = ["address_info.country_code", "=", "US"]
NO_AKHI = ["address_info.zip", "not_regex", "^(99[5-9]|96[78])"]
_last = [0.0]


def haversine_mi(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 3958.8 * math.asin(math.sqrt(a))


_GEO = {}


def geocode(place):
    """OpenStreetMap Nominatim (free; usage policy: <= 1 request/second, identify the app). Cached per process."""
    key = " ".join((place or "").lower().split())
    if key in _GEO:
        return _GEO[key]
    _GEO[key] = _geocode(place)
    return _GEO[key]


def _geocode(place):
    wait = 1.1 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"format": "jsonv2", "limit": 1, "countrycodes": "us", "q": place})
    req = urllib.request.Request(url, headers={"User-Agent": "prospect-hunter/0.1"})
    res = json.load(urllib.request.urlopen(req, timeout=30))
    if not res:
        raise ValueError(f"could not find {place!r}")
    return float(res[0]["lat"]), float(res[0]["lon"]), res[0].get("display_name")


def state_code(s):
    s = (s or "").strip()
    if s.upper() in STATES:
        return s.upper()
    code = STATE_NAMES.get(s.lower())
    if not code:
        raise ValueError(f"unknown state {s!r}")
    return code


def resolve(loc):
    """Normalize a location input. Adds center coordinates for radius searches."""
    t = loc.get("type")
    if t == "radius":
        lat, lng, disp = (loc["lat"], loc["lng"], loc.get("display")) if "lat" in loc else geocode(loc["place"])
        return {"type": "radius", "place": loc["place"], "miles": float(loc["miles"]), "lat": lat, "lng": lng,
                "display": disp, "label": f"{loc['place']} {float(loc['miles']):g}mi"}
    if t == "state":
        st = state_code(loc["state"])
        return {"type": "state", "state": st, "label": st}
    if t == "national":
        return {"type": "national", "label": "national"}
    raise ValueError(f"location type must be radius, state or national, got {t!r}")


def filters(loc):
    """Provider filter clauses for the location (business-listings filter syntax)."""
    if loc["type"] == "radius":
        dlat = loc["miles"] / 69.0
        dlng = loc["miles"] / (69.17 * max(0.2, math.cos(math.radians(loc["lat"]))))
        # No country clause here: the box already pins the area, and the provider allows at most 8 filter
        # conditions per query (the related-trade query uses the other 4).
        return [["latitude", ">", loc["lat"] - dlat], "and", ["latitude", "<", loc["lat"] + dlat], "and",
                ["longitude", ">", loc["lng"] - dlng], "and", ["longitude", "<", loc["lng"] + dlng]]
    if loc["type"] == "state":
        # provider 'regex' rejected \d patterns (0 rows); a case-sensitive like on ", ST " is reliable,
        # and contains() re-checks the parsed state locally
        return [US, "and", ["address", "like", f"%, {loc['state']} %"]]
    return [US, "and", NO_AKHI]


def contains(loc, item):
    """Exact check after the coarse provider filter (bounding box -> circle; state -> parsed state)."""
    if loc["type"] == "state":
        return state_of(item.get("address")) == loc["state"]
    if loc["type"] != "radius":
        return True
    lat, lng = item.get("latitude"), item.get("longitude")
    return lat is not None and lng is not None and haversine_mi(loc["lat"], loc["lng"], lat, lng) <= loc["miles"]


def state_of(address):
    m = re.search(r",\s*([A-Z]{2})\s+\d{5}", address or "")
    return m.group(1) if m else ""


_REV = {}


def reverse(lat, lng, cache_path=None):
    """Nearest city and state for a point (OpenStreetMap Nominatim, free, <= 1 request/second). Cached on disk.
    For service-area listings that hide their address but still have map coordinates."""
    import os
    key = f"{round(lat, 3)},{round(lng, 3)}"
    if cache_path and not _REV:
        try:
            _REV.update(json.load(open(cache_path)))
        except (OSError, ValueError):
            pass
    if key in _REV:
        return _REV[key]
    wait = 1.1 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()
    url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
        {"format": "jsonv2", "lat": lat, "lon": lng, "zoom": 10, "addressdetails": 1})
    try:
        a = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "prospect-hunter/0.1"}),
                                             timeout=30)).get("address") or {}
    except Exception:  # noqa: BLE001 - a missing city is not worth failing a run
        return None
    city = a.get("city") or a.get("town") or a.get("village") or a.get("hamlet") or a.get("county") or ""
    st = STATE_NAMES.get((a.get("state") or "").lower(), "")
    _REV[key] = {"city": city, "state": st}
    if cache_path:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        json.dump(_REV, open(cache_path, "w"))
    return _REV[key]

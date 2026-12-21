# ==============================================================================
# Geolocation & Reverse Geocoding Service (geo_service.py)
# ==============================================================================
# Purpose: Calculates GPS distances (Haversine), parses raw coordinates, and
# resolves lat/lon coordinates into readable street/area names via MapmyIndia
# (Mappls) with OpenStreetMap Nominatim fallback and in-memory caching.
# Connected modules/tables: Uses .env credentials and external Mappls /
# Nominatim HTTP APIs; called by attendance punch and location endpoints.
# ==============================================================================

# Standard library imports for HTTP requests, math, parsing, and paths
import urllib.request
import urllib.parse
import json
import logging
import math
import os
import time
import re
from typing import Tuple, Optional
from pathlib import Path

# Load .env so MapmyIndia API credentials are available in os.environ
try:
    from dotenv import load_dotenv
    load_dotenv()
    _backend_env = Path(__file__).resolve().parent.parent.parent / ".env"
    if _backend_env.exists():
        load_dotenv(dotenv_path=_backend_env)
except Exception:
    pass

# Manually parse .env if python-dotenv did not load MAPMYINDIA_CLIENT_ID
if not os.getenv("MAPMYINDIA_CLIENT_ID"):
    try:
        _backend_env = Path(__file__).resolve().parent.parent.parent / ".env"
        if not _backend_env.exists():
            _backend_env = Path(".env").resolve()
        if _backend_env.exists():
            with open(_backend_env, "r", encoding="utf-8", errors="ignore") as _f:
                for _line in _f:
                    _line = _line.strip()
                    if _line and not _line.startswith("#") and "=" in _line:
                        _k, _v = _line.split("=", 1)
                        _k = _k.strip()
                        _v = _v.strip().strip("'\"")
                        if _k and _k not in os.environ:
                            os.environ[_k] = _v
    except Exception:
        pass

# Module logger and in-memory geocode / OAuth token caches
logger = logging.getLogger(__name__)

# Cache resolved coordinates (rounded to 3 decimal places, ~110m) to reduce API calls
_GEO_CACHE = {}
_MAPPLS_TOKEN_CACHE = {"token": None, "expires_at": 0}
# Disabled so punches resolve to street addresses instead of snapping to "LA ESFERA Head Office"
OFFICE_GEOFENCE_SNAP_ENABLED = False


# Computes the great-circle distance in meters between two GPS coordinates.
# Inputs: lat1, lon1, lat2, lon2 (floats). Output: distance in meters (large sentinel if missing).
def calculate_haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Haversine formula calculating distance in meters between two GPS coordinates."""
    if lat1 is None or lon1 is None or lat2 is None or lon2 is None:
        return 999999999.0
    # Convert degrees to radians and apply the Haversine formula
    R = 6371000.0  # Earth radius in meters
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return R * c


# Extracts latitude and longitude floats from a dict or comma-separated coordinate string.
# Inputs: loc_input (dict, str, or other). Output: (lat, lon) tuple or (None, None).
def parse_coordinates(loc_input) -> Tuple[Optional[float], Optional[float]]:
    """Extracts latitude and longitude from dict, string or tuple."""
    if not loc_input:
        return None, None
    # Handle dictionary payloads containing latitude and longitude keys
    if isinstance(loc_input, dict):
        try:
            lat = loc_input.get("latitude")
            lon = loc_input.get("longitude")
            if lat is not None and lon is not None:
                return float(lat), float(lon)
        except Exception:
            return None, None
    # Search string representation for a "lat, lon" decimal pair
    s = str(loc_input).strip()
    match = re.search(r"(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)", s)
    if match:
        try:
            return float(match.group(1)), float(match.group(2))
        except Exception:
            pass
    return None, None


# Fetches or returns a cached OAuth 2.0 client-credentials token for MapmyIndia (Mappls).
# Inputs: none (reads MAPMYINDIA_CLIENT_ID/SECRET from env). Output: token string or None.
def _get_mappls_token() -> Optional[str]:
    """Retrieves or refreshes OAuth 2.0 access token for MapmyIndia (Mappls) APIs."""
    global _MAPPLS_TOKEN_CACHE
    now = time.time()
    # Reuse cached token if it has not expired
    if _MAPPLS_TOKEN_CACHE.get("token") and now < _MAPPLS_TOKEN_CACHE.get("expires_at", 0):
        return _MAPPLS_TOKEN_CACHE["token"]

    client_id = os.getenv("MAPMYINDIA_CLIENT_ID")
    client_secret = os.getenv("MAPMYINDIA_CLIENT_SECRET")
    if not client_id or not client_secret:
        return None

    # Request a new client-credentials token from Mappls OAuth endpoint
    try:
        url = "https://outpost.mappls.com/api/security/oauth/token"
        data = urllib.parse.urlencode({
            "grant_type": "client_credentials",
            "client_id": client_id.strip(),
            "client_secret": client_secret.strip()
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"}
        )
        with urllib.request.urlopen(req, timeout=4.0) as res:
            res_data = json.loads(res.read().decode("utf-8"))
            token = res_data.get("access_token")
            expires_in = int(res_data.get("expires_in", 86400))
            if token:
                _MAPPLS_TOKEN_CACHE = {
                    "token": token,
                    "expires_at": now + expires_in - 300  # refresh 5 mins before expiry
                }
                return token
    except Exception as e:
        logger.warning(f"MapmyIndia OAuth token generation note: {e}")

    return None


# Calls MapmyIndia reverse geocoding via static REST key first, then OAuth token.
# Inputs: lat, lon (floats). Output: cleaned address string or None.
def _reverse_geocode_mappls(lat: float, lon: float) -> Optional[str]:
    """Calls MapmyIndia (Mappls) Reverse Geocoding API via Static REST Key or OAuth Token."""
    # 1. Primary: use static REST key via search.mappls.com
    rest_key = os.getenv("MAPMYINDIA_REST_KEY") or os.getenv("MAPMYINDIA_STATIC_KEY")
    if rest_key and rest_key.strip():
        try:
            url = f"https://search.mappls.com/search/address/rev-geocode?lat={lat}&lng={lon}&access_token={rest_key.strip()}"
            req = urllib.request.Request(url, headers={
                "User-Agent": "Quickchex-HRMS-Attendance/2.0"
            })
            with urllib.request.urlopen(req, timeout=4.0) as res:
                data = json.loads(res.read().decode("utf-8"))
                results = data.get("results", [])
                if results and isinstance(results, list):
                    first = results[0]
                    formatted = first.get("formatted_address", "")
                    if formatted:
                        # Strip trailing "(India)" and normalize pin code formatting
                        clean = re.sub(r"\s*\(India\)$", "", formatted.strip())
                        clean = re.sub(r"\.\s*Pin-(\d{6})", r" - \1", clean)
                        return clean

                    # Assemble address from component fields if formatted_address is empty
                    parts = []
                    for field in ["poi", "street", "subLocality", "locality", "city", "pincode"]:
                        val = (first.get(field) or "").strip()
                        if val and val not in parts:
                            parts.append(val)
                    if parts:
                        return ", ".join(parts)
        except Exception as e:
            logger.warning(f"MapmyIndia static key rev_geocode note for ({lat}, {lon}): {e}")

    # 2. Secondary: use OAuth 2.0 token via apis.mappls.com
    token = _get_mappls_token()
    if token:
        try:
            url = f"https://apis.mappls.com/advancedmaps/v1/{token}/rev_geocode?lat={lat}&lng={lon}"
            req = urllib.request.Request(url, headers={
                "User-Agent": "Quickchex-HRMS-Attendance/2.0"
            })
            with urllib.request.urlopen(req, timeout=4.0) as res:
                data = json.loads(res.read().decode("utf-8"))
                results = data.get("results", [])
                if results and isinstance(results, list):
                    first = results[0]
                    formatted = first.get("formatted_address", "")
                    if formatted:
                        clean = re.sub(r"\s*\(India\)$", "", formatted.strip())
                        clean = re.sub(r"\.\s*Pin-(\d{6})", r" - \1", clean)
                        return clean

                    parts = []
                    for field in ["poi", "street", "subSubLocality", "subLocality", "locality", "city", "pincode"]:
                        val = (first.get(field) or "").strip()
                        if val and val not in parts:
                            parts.append(val)
                    if parts:
                        return ", ".join(parts)
        except Exception as e:
            logger.warning(f"MapmyIndia OAuth rev_geocode lookup note for ({lat}, {lon}): {e}")

    return None


# Resolves GPS coordinates to a human-readable address with optional caching and Nominatim fallback.
# Inputs: lat, lon (floats), use_cache (bool). Output: address string or "GPS (lat, lon)" fallback.
def reverse_geocode(lat: float, lon: float, use_cache: bool = True) -> str:
    """
    Reverse geocodes (lat, lon) to a human-readable location address (e.g. 'Andheri East, Mumbai')
    using MapmyIndia (Mappls) with fallback to OpenStreetMap Nominatim and optional caching.
    """
    if lat is None or lon is None:
        return ""

    # Check in-memory cache keyed by ~110m rounded coordinates
    cache_key = (round(lat, 3), round(lon, 3))
    if use_cache and cache_key in _GEO_CACHE:
        return _GEO_CACHE[cache_key]

    # 1. Primary: try MapmyIndia (Mappls) reverse geocoding
    mappls_addr = _reverse_geocode_mappls(lat, lon)
    if mappls_addr:
        if use_cache:
            _GEO_CACHE[cache_key] = mappls_addr
        return mappls_addr

    # 2. Secondary fallback: OpenStreetMap Nominatim API
    try:
        url = f"https://nominatim.openstreetmap.org/reverse?format=json&lat={lat}&lon={lon}&zoom=18&addressdetails=1"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Quickchex-HRMS-Attendance/2.0 (contact: admin@laesfera.co)",
                "Accept-Language": "en-US,en;q=0.9"
            }
        )
        with urllib.request.urlopen(req, timeout=3.5) as response:
            data = json.loads(response.read().decode("utf-8"))
            addr_data = data.get("address", {})

            # Pick street, suburb/neighbourhood, and city fields from Nominatim response
            road = addr_data.get("road") or addr_data.get("pedestrian") or ""
            suburb = (
                addr_data.get("suburb")
                or addr_data.get("neighbourhood")
                or addr_data.get("residential")
                or addr_data.get("city_district")
                or ""
            )
            city = (
                addr_data.get("city")
                or addr_data.get("town")
                or addr_data.get("county")
                or addr_data.get("state_district")
                or ""
            )

            # Build the cleanest short label from available address components
            if suburb and city and suburb.lower() != city.lower():
                resolved = f"{suburb}, {city}"
            elif road and (suburb or city):
                resolved = f"{road}, {suburb or city}"
            elif suburb or city:
                resolved = suburb or city
            else:
                disp = data.get("display_name", "")
                if disp:
                    parts = [p.strip() for p in disp.split(",") if p.strip()]
                    resolved = ", ".join(parts[:2])
                else:
                    resolved = f"GPS ({lat:.4f}, {lon:.4f})"

            # Cache successful Nominatim resolution when caching is enabled
            if resolved:
                if use_cache:
                    _GEO_CACHE[cache_key] = resolved
                return resolved
    except Exception as e:
        logger.warning(f"Reverse geocode lookup note for ({lat}, {lon}): {e}")

    # Return raw GPS coordinates without caching so future attempts can retry
    fallback = f"GPS ({lat:.4f}, {lon:.4f})"
    return fallback


# Resolves the display location name for a punch using GPS, work mode, and optional geofence snap.
# Inputs: lat, lon, office settings, work_mode, client_site_name, default_name. Output: location string.
def resolve_location_name(
    lat: Optional[float],
    lon: Optional[float],
    office_name: Optional[str] = "LA ESFERA Head Office",
    office_lat: Optional[float] = 19.1365,
    office_lon: Optional[float] = 72.8595,
    office_radius: float = 1000.0,
    work_mode: str = "OFFICE",
    client_site_name: Optional[str] = None,
    default_name: Optional[str] = None,
) -> str:
    """
    Determines real human-readable location using:
    1. Office Geofence (returns office name e.g. 'LA ESFERA Head Office' if inside radius <= 1000m)
    2. Client site matching if client site specified
    3. MapmyIndia (Mappls) reverse geocode (e.g. 'Mahakali Caves Road, Andheri East, Mumbai')
    4. Meaningful fallback based on work mode (Never plain 'Location Detected')
    """
    w_mode = str(work_mode or "OFFICE").strip().upper()

    # Resolve GPS coordinates when valid non-zero lat/lon are provided
    if lat is not None and lon is not None and abs(lat) > 0.0001 and abs(lon) > 0.0001:
        # Optional office geofence snap (currently disabled via OFFICE_GEOFENCE_SNAP_ENABLED)
        if OFFICE_GEOFENCE_SNAP_ENABLED and office_lat is not None and office_lon is not None:
            dist = calculate_haversine_distance(lat, lon, office_lat, office_lon)
            if dist <= (office_radius or 1000.0):
                return office_name or "LA ESFERA Head Office"

        # Reverse geocode coordinates to a street/area address (bypass cache so every punch hits MapmyIndia)
        real_addr = reverse_geocode(lat, lon, use_cache=False)
        if real_addr and not real_addr.startswith("GPS ("):
            if w_mode == "CLIENT_SITE" and client_site_name:
                return f"{client_site_name} ({real_addr})"
            return real_addr
        elif real_addr:
            if OFFICE_GEOFENCE_SNAP_ENABLED and w_mode == "OFFICE":
                return office_name or default_name or real_addr
            if w_mode == "CLIENT_SITE" and client_site_name:
                return client_site_name if OFFICE_GEOFENCE_SNAP_ENABLED else f"{client_site_name} ({real_addr})"
            return real_addr

    # Work-mode fallbacks when GPS coordinates are unavailable
    if w_mode == "OFFICE":
        return (office_name or default_name or "Office HQ") if OFFICE_GEOFENCE_SNAP_ENABLED else "Office (GPS Unavailable)"
    elif w_mode == "CLIENT_SITE":
        return (client_site_name or "Client Site") if OFFICE_GEOFENCE_SNAP_ENABLED else (
            f"{client_site_name} (GPS Unavailable)" if client_site_name else "Client Site (GPS Unavailable)"
        )
    elif w_mode in ("WFH", "WORK_FROM_HOME"):
        return (default_name or "Remote / Home") if OFFICE_GEOFENCE_SNAP_ENABLED else "Remote / Home (GPS Unavailable)"

    return (default_name or office_name or "Office HQ") if OFFICE_GEOFENCE_SNAP_ENABLED else "GPS Unavailable"


# Normalizes a raw punch location (coords dict, coordinate string, or address text) into a display address.
# Inputs: loc_input, optional lat/lon, optional default_loc. Output: formatted location string.
def format_punch_location(loc_input, lat: Optional[float] = None, lon: Optional[float] = None, default_loc: Optional[str] = None) -> str:
    """Converts raw location input (coordinates dict/string) into a resolved dynamic address using MapmyIndia."""
    if not loc_input and lat is None and lon is None:
        return default_loc or ""

    # 1. Prioritize explicit GPS coordinates with MapmyIndia reverse geocoding
    if lat is not None and lon is not None and abs(lat) > 0.0001 and abs(lon) > 0.0001:
        addr = reverse_geocode(lat, lon)
        if addr and not addr.startswith("GPS ("):
            return addr

    # 2. Extract coordinates if loc_input is a coordinate dict or "lat, lon" string
    p_lat, p_lon = parse_coordinates(loc_input)
    if p_lat is not None and p_lon is not None and abs(p_lat) > 0.0001 and abs(p_lon) > 0.0001:
        addr = reverse_geocode(p_lat, p_lon)
        if addr and not addr.startswith("GPS ("):
            return addr

    # 3. Return loc_input directly if it is already a meaningful text address
    s = str(loc_input or "").strip()
    if s and s.lower() not in ("location detected", "none", "null", "—", "-"):
        return s

    return default_loc or s or ""



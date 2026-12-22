"""Public reach membership, candidate screening and observed peak delays."""
from datetime import timedelta
from math import hypot

from aiohttp import ClientError

from .api import distance_km

ROOT = "https://www.vigicrues.gouv.fr/services/"
LEVELS = {1: "vert", 2: "jaune", 3: "orange", 4: "rouge"}


def peak_time(series):
    """Require one distinct peak, bounded on both sides by lower readings."""
    if len(series) < 5:
        return None
    peak = max(series, key=lambda obs: obs.value)
    index = series.index(peak)
    if index < 2 or index > len(series) - 3:
        return None
    if sum(obs.value == peak.value for obs in series) != 1:
        return None
    if any(peak.value - min(obs.value for obs in side) < 50
           for side in (series[:index], series[index + 1:])):
        return None
    if any(a.observed_at - b.observed_at > timedelta(minutes=45)
           for a, b in zip(series, series[1:])):
        return None
    return peak.observed_at


def observed_delay(local, remote):
    first, last = peak_time(remote), peak_time(local)
    if first and last and first < last:
        return round((last - first).total_seconds() / 60)
    return None


def nearest_reaches(features, station):
    distances = {}
    for item in features:
        geometry = item["geometry"]
        lines = geometry["coordinates"]
        if geometry["type"] == "LineString":
            lines = [lines]
        if geometry["type"] not in ("LineString", "MultiLineString"):
            continue
        code = item["properties"]["CdEntCru"]
        for line in lines:
            for x, y, *_ in line:
                distance = hypot((x - station.longitude) * 0.7, y - station.latitude)
                if distance < 0.05 and distance < distances.get(code, 1):
                    distances[code] = distance
    return sorted(distances, key=distances.get)[:3]


async def get_json(session, path, **params):
    async with session.get(ROOT + path, params=params, timeout=7) as response:
        response.raise_for_status()
        return await response.json(content_type=None)


async def discover(session, station, cache):
    """Only match reaches listing the exact station identifier."""
    try:
        features = (await get_json(session, "InfoVigiCru.geojson"))["features"]
        if not cache.get("reach"):
            for code in nearest_reaches(features, station):
                result = await get_json(session, "TronEntVigiCru.json",
                                        CdEntVigiCru=code, TypEntVigiCru=8)
                members = result["ListEntVigiCru"][0].get("aNMoinsUn") or []
                codes = [row["CdEntVigiCruInferieur"] for row in members]
                if station.code in codes:
                    cache.update(reach=code, codes=codes)
                    break
        if not cache.get("reach"):
            return {}
        info = next((f["properties"] for f in features
                     if f["properties"]["CdEntCru"] == cache["reach"]), None)
        if not info:
            return {}
        return {"reach": cache["reach"], "name": info["LbEntCru"],
                "level": LEVELS.get(int(info["NivInfViCr"]))}
    except (ClientError, TimeoutError, ValueError, TypeError, IndexError, KeyError, AttributeError):
        return {}


def candidates(rows, station, members):
    local = next((row for row in rows if row["code_station"] == station.code), None)
    if not local or local.get("code_systeme_alti_site") is None or not local.get("code_cours_eau") or local.get("altitude_ref_alti_station") is None:
        return []
    found = []
    for row in rows:
        code = row["code_station"]
        if not row.get("en_service") or code[:8] == station.code[:8]:
            continue
        if row.get("code_cours_eau") != local["code_cours_eau"]:
            continue
        if row.get("code_systeme_alti_site") != local.get("code_systeme_alti_site"):
            continue
        altitude = row.get("altitude_ref_alti_station")
        if altitude is None or altitude <= local["altitude_ref_alti_station"]:
            continue
        lat, lon = row["latitude_station"], row["longitude_station"]
        distance = distance_km(station.latitude, station.longitude, lat, lon)
        found.append({"code": code, "same_reach": code in members, "name": row.get("libelle_station"),
                      "latitude": lat, "longitude": lon, "distance_km": round(distance, 2)})
    return sorted(found, key=lambda row: row["distance_km"])[:6]

"""/api/v1/weather: current conditions and forecast from Open-Meteo.

Open-Meteo is free for non-commercial use without an API key and requires
attribution, which the shell shows on the weather screen. Commercial use needs
their paid plan: see the risks table in ARCHITECTURE.md.

Results are cached for 15 minutes. When the device is offline the last good
forecast is returned with ``stale: true`` and its age, never invented data.
"""
from __future__ import annotations

import time

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query

from ..common.auth import Principal
from ..core import Core, get_core, require

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
CACHE_SECONDS = 15 * 60
ATTRIBUTION = "Weather data by Open-Meteo.com"

# WMO weather interpretation codes -> (description, icon key used by the shell)
WMO = {
    0: ("Clear", "clear"), 1: ("Mostly clear", "clear"), 2: ("Partly cloudy", "partly"),
    3: ("Overcast", "cloudy"), 45: ("Fog", "fog"), 48: ("Freezing fog", "fog"),
    51: ("Light drizzle", "drizzle"), 53: ("Drizzle", "drizzle"), 55: ("Heavy drizzle", "drizzle"),
    56: ("Freezing drizzle", "sleet"), 57: ("Freezing drizzle", "sleet"),
    61: ("Light rain", "rain"), 63: ("Rain", "rain"), 65: ("Heavy rain", "rain"),
    66: ("Freezing rain", "sleet"), 67: ("Freezing rain", "sleet"),
    71: ("Light snow", "snow"), 73: ("Snow", "snow"), 75: ("Heavy snow", "snow"), 77: ("Snow grains", "snow"),
    80: ("Light showers", "rain"), 81: ("Showers", "rain"), 82: ("Heavy showers", "rain"),
    85: ("Snow showers", "snow"), 86: ("Heavy snow showers", "snow"),
    95: ("Thunderstorm", "storm"), 96: ("Thunderstorm with hail", "storm"), 99: ("Thunderstorm with hail", "storm"),
}


def describe(code: int | None) -> tuple[str, str]:
    return WMO.get(code if code is not None else -1, ("Unknown", "cloudy"))


class Weather:
    def __init__(self, core: Core):
        self.core = core
        self._cache: dict[tuple, tuple[float, dict]] = {}

    async def forecast(self, location: dict, units: str = "metric") -> dict:
        key = (round(location["latitude"], 3), round(location["longitude"], 3), units)
        cached = self._cache.get(key)
        if cached and time.time() - cached[0] < CACHE_SECONDS:
            return cached[1]
        if self.core.config.offline:
            return self._stale_or_error(cached, "Offline mode is on")
        params = {
            "latitude": location["latitude"],
            "longitude": location["longitude"],
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,is_day",
            "hourly": "temperature_2m,weather_code,precipitation_probability",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
            "forecast_days": 6,
            "forecast_hours": 12,
            "timezone": "auto",
        }
        if units == "imperial":
            params |= {"temperature_unit": "fahrenheit", "wind_speed_unit": "mph"}
        try:
            r = await self.core.http.get(FORECAST_URL, params=params)
            r.raise_for_status()
            raw = r.json()
        except httpx.HTTPStatusError as e:
            reason = ("The weather service is busy; trying again shortly" if e.response.status_code == 429
                      else f"The weather service returned an error ({e.response.status_code})")
            return self._stale_or_error(cached, reason)
        except (httpx.HTTPError, ValueError) as e:
            return self._stale_or_error(cached, f"Weather service unreachable ({type(e).__name__})")
        result = self._shape(raw, location, units)
        self._cache[key] = (time.time(), result)
        return result

    @staticmethod
    def _stale_or_error(cached, reason: str) -> dict:
        if cached:
            data = dict(cached[1])
            data.update(stale=True, stale_reason=reason, age_minutes=int((time.time() - cached[0]) / 60))
            return data
        raise ConnectionError(reason)

    @staticmethod
    def _shape(raw: dict, location: dict, units: str) -> dict:
        cur = raw.get("current", {})
        text, icon = describe(cur.get("weather_code"))
        d = raw.get("daily", {})
        h = raw.get("hourly", {})
        days = []
        for i, day in enumerate(d.get("time", [])):
            dt, di = describe(d["weather_code"][i])
            days.append({
                "date": day, "condition": dt, "icon": di,
                "high": d["temperature_2m_max"][i], "low": d["temperature_2m_min"][i],
                "precip_chance": d["precipitation_probability_max"][i],
                "sunrise": d.get("sunrise", [None] * (i + 1))[i], "sunset": d.get("sunset", [None] * (i + 1))[i],
            })
        hours = []
        for i, t in enumerate(h.get("time", [])):
            ht, hi = describe(h["weather_code"][i])
            hours.append({"time": t, "temperature": h["temperature_2m"][i], "icon": hi,
                          "precip_chance": h.get("precipitation_probability", [None] * (i + 1))[i]})
        return {
            "location": location["name"],
            "units": units,
            "temperature_unit": "°F" if units == "imperial" else "°C",
            "current": {
                "temperature": cur.get("temperature_2m"),
                "feels_like": cur.get("apparent_temperature"),
                "humidity": cur.get("relative_humidity_2m"),
                "wind": cur.get("wind_speed_10m"),
                "wind_unit": "mph" if units == "imperial" else "km/h",
                "condition": text, "icon": icon, "is_day": bool(cur.get("is_day", 1)),
                "time": cur.get("time"),
            },
            "daily": days,
            "hourly": hours,
            "attribution": ATTRIBUTION,
            "stale": False,
        }

    async def search(self, q: str) -> list[dict]:
        if self.core.config.offline:
            raise ConnectionError("Offline mode is on")
        try:
            r = await self.core.http.get(GEOCODE_URL, params={"name": q, "count": 8, "language": "en", "format": "json"})
            r.raise_for_status()
            results = r.json().get("results") or []
        except (httpx.HTTPError, ValueError) as e:
            raise ConnectionError(f"Place search unreachable ({type(e).__name__})") from e
        out = []
        for p in results:
            region = ", ".join(x for x in (p.get("admin1"), p.get("country")) if x)
            out.append({"name": p["name"], "region": region,
                        "latitude": p["latitude"], "longitude": p["longitude"]})
        return out


router = APIRouter(prefix="/weather", tags=["weather"])


@router.get("")
async def get_weather(_: Principal = Depends(require("weather:read")), core: Core = Depends(get_core)):
    s = core.modules["settings"]
    location = s.get("weather.location")
    if not location:
        raise HTTPException(409, "No weather location set. Choose one in Settings.")
    try:
        return await core.modules["weather"].forecast(location, s.get("locale.units"))
    except ConnectionError as e:
        raise HTTPException(503, str(e)) from e


@router.get("/places")
async def places(q: str = Query(min_length=2, max_length=80), _: Principal = Depends(require("weather:read")),
                 core: Core = Depends(get_core)):
    try:
        return await core.modules["weather"].search(q)
    except ConnectionError as e:
        raise HTTPException(503, str(e)) from e

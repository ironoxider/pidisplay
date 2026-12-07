#!/usr/bin/env python3
"""Current weather for the AV Display info bar, from Open-Meteo (free, no account or key).

Writes two lines to --out: the time it was fetched (seconds since 1970) and the text for the
bar, e.g. "42°F  Partly cloudy   High 48°  Low 35°". The bar hides the weather if the file is
more than 3 hours old, so a lost connection never leaves an old forecast on screen.

The ZIP code is turned into a location once and remembered in --cache. Outside the US, or if
the lookup fails, give --lat and --lon instead.

  python3 weather.py --zip 07030 --units F --out /run/av-display/weather.txt
"""

import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request

# Open-Meteo weather codes (WMO) -> words for the bar.
CODES = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy",
    45: "Fog", 48: "Fog",
    51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
    71: "Snow", 73: "Snow", 75: "Heavy snow", 77: "Snow",
    80: "Showers", 81: "Showers", 82: "Heavy showers", 85: "Snow showers", 86: "Snow showers",
    95: "Thunderstorms", 96: "Thunderstorms", 99: "Thunderstorms",
}


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "av-display"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def locate_zip(zip_code):
    """US ZIP code -> (lat, lon). Open-Meteo's place search first, Zippopotam as a fallback."""
    q = urllib.parse.urlencode({"name": zip_code, "count": 1, "countryCode": "US"})
    try:
        results = get_json("https://geocoding-api.open-meteo.com/v1/search?" + q).get("results")
        if results:
            return float(results[0]["latitude"]), float(results[0]["longitude"])
    except Exception:
        pass
    place = get_json("https://api.zippopotam.us/us/" + urllib.parse.quote(zip_code))["places"][0]
    return float(place["latitude"]), float(place["longitude"])


def location(args):
    if args.lat and args.lon:
        return float(args.lat), float(args.lon)
    if not args.zip:
        sys.exit("weather: set WEATHER_ZIP, or WEATHER_LAT and WEATHER_LON")
    try:
        with open(args.cache) as f:
            saved = json.load(f)
        if saved.get("zip") == args.zip:
            return saved["lat"], saved["lon"]
    except (OSError, ValueError, KeyError):
        pass
    lat, lon = locate_zip(args.zip)
    try:
        os.makedirs(os.path.dirname(args.cache), exist_ok=True)
        with open(args.cache, "w") as f:
            json.dump({"zip": args.zip, "lat": lat, "lon": lon}, f)
    except OSError:
        pass
    return lat, lon


def weather_text(data, units):
    cur, day = data["current"], data["daily"]
    desc = CODES.get(int(cur.get("weather_code", -1)), "")
    text = f"{round(cur['temperature_2m'])}°{units}"
    if desc:
        text += f"  {desc}"
    hi, lo = day.get("temperature_2m_max", [None])[0], day.get("temperature_2m_min", [None])[0]
    if hi is not None and lo is not None:
        text += f"   High {round(hi)}°  Low {round(lo)}°"
    return text


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--zip", default="")
    p.add_argument("--lat", default="")
    p.add_argument("--lon", default="")
    p.add_argument("--units", default="F", type=str.upper, choices=["F", "C"])
    p.add_argument("--out", required=True)
    p.add_argument("--cache", default="/var/lib/av-display/weather-location.json")
    args = p.parse_args(argv)

    lat, lon = location(args)
    q = urllib.parse.urlencode({
        "latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}",
        "current": "temperature_2m,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min",
        "temperature_unit": "fahrenheit" if args.units == "F" else "celsius",
        "timezone": "auto", "forecast_days": 1,
    })
    text = weather_text(get_json("https://api.open-meteo.com/v1/forecast?" + q), args.units)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    tmp = args.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(f"{int(time.time())}\n{text}\n")
    os.replace(tmp, args.out)   # the bar never reads a half-written file
    print(text)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:   # network down, service changed: keep the old text, say why
        sys.exit(f"weather: could not get the weather: {e}")

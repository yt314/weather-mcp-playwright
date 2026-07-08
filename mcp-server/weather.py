from typing import Any
import httpx
from mcp.server.fastmcp import FastMCP
import os

from urllib.parse import urlencode

mcp = FastMCP("weather")

NWS_API_BASE = "https://api.weather.gov"
USER_AGENT = "weather-app/1.0"


async def make_nws_request(url: str) -> dict[str, Any] | None:
    """Make a request to the NWS API with proper error handling."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/geo+json"}
    # Netfree SSL
    transport = httpx.AsyncHTTPTransport(verify=False)
    
    async with httpx.AsyncClient(transport=transport) as client:
        try:
            response = await client.get(url, headers=headers, timeout=30.0)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            return {"error": str(e)}


def format_alert(feature: dict) -> str:
    """Format an alert feature into a readbale string"""
    props = feature["properties"]
    return f"""
Event: {props.get("event", "Unknown")}
Area: {props.get("areaDesc","Unknown")}
Severity:{props.get("severity","Unknown")}
Description:{props.get("description", "No description available")}
Instructions:{props.get("instructions", "No specific instructions provided")}
"""


@mcp.tool()
async def get_alerts(state: str) -> str:
    """Get weather alerts for a US state

    Args:
        state: Two-letter US state code (e.g. CA, NY)
    """
    
    url = f"{NWS_API_BASE}/alerts/active/area/{state}"
    data = await make_nws_request(url)
    
    if not data or "features" not in data:
        return "Unable to fetch alerts or no alerts found."
    
    if not data["features"]:
        return "No Active alerts for this state."
    
    alerts = [format_alert(feature) for feature in data["features"]]
    return "\n---\n".join(alerts)

@mcp.tool()
async def get_forecast(latitude: float, longitude: float) -> str:
    """Get weather forecast for a location.
    
    Args:
        latitude: Latitude of the location
        longitude: Longitude of the location
    """
    
    points_url = f"{NWS_API_BASE}/points/{latitude},{longitude}"
    points_data = await make_nws_request(points_url)
    
    if not points_data:
        return "Unable to fetch forecast data for this location " + points_url
    
    forecast_url = points_data["properties"]["forecast"]
    forecast_data = await make_nws_request(forecast_url)
    
    if not forecast_data:
        return "Unable to fetch detailed forecast"
    
    periods = forecast_data["properties"]["periods"]
    forecasts = []
    for period in periods[:5]:
        forecast = f"""
        {period["name"]}:
        Temperture:{period["temperature"]}°{period["temperatureUnit"]}
        Wind: {period["windSpeed"]}  {period["windDirection"]}
        Forecast:{period["detailedForecast"]}
        """
        forecasts.append(forecast)
        
    return "\n---\n".join(forecasts)

def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    # Print startup message to stderr so we don't pollute stdout (JSON-RPC).
    import sys
    print('Weather MCP Server is running', file=sys.stderr)
    main()


# --- Israeli forecast tools (basic implementation using Open-Meteo as fallback) ---
# Map of common Israeli city names to coordinates (latitude, longitude)
CITY_COORDS: dict[str, tuple[float, float]] = {
    "tel aviv": (32.0853, 34.7818),
    "tel-aviv": (32.0853, 34.7818),
    "telaviv": (32.0853, 34.7818),
    "jerusalem": (31.7683, 35.2137),
    "jerusalm": (31.7683, 35.2137),
    "haifa": (32.7940, 34.9896),
    "beer sheva": (31.2518, 34.7915),
    "beersheva": (31.2518, 34.7915),
    "beer-sheva": (31.2518, 34.7915),
    "bnei brak": (32.0858, 34.8555),
    "eilat": (29.5577, 34.9519),
}


async def _fetch_open_meteo_forecast(lat: float, lon: float) -> dict[str, Any] | None:
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        "&daily=temperature_2m_max,temperature_2m_min,weathercode&timezone=auto"
    )
    transport = httpx.AsyncHTTPTransport(verify=False)
    async with httpx.AsyncClient(transport=transport, timeout=30.0) as client:
        try:
            r = await client.get(url)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            return {"error": str(e)}


async def _geocode_city_israel(city: str) -> tuple[float, float] | None:
    """Use Nominatim (OpenStreetMap) to geocode a city constrained to Israel."""
    params = {
        "q": city,
        "format": "json",
        "limit": 1,
        "countrycodes": "il",
        "addressdetails": 0,
    }
    url = "https://nominatim.openstreetmap.org/search?" + urlencode(params)
    headers = {"User-Agent": USER_AGENT}
    transport = httpx.AsyncHTTPTransport(verify=False)
    async with httpx.AsyncClient(transport=transport, timeout=20.0) as client:
        try:
            r = await client.get(url, headers=headers)
            r.raise_for_status()
            data = r.json()
            if not data:
                return None
            item = data[0]
            return float(item["lat"]), float(item["lon"])
        except Exception:
            return None


@mcp.tool()
async def get_forecast_israel(city: str) -> str:
    """Get a simple multi-day forecast for a common Israeli city name.

    Args:
        city: City name (e.g. 'Tel Aviv', 'Jerusalem')
    """
    key = city.strip().lower()
    coords = CITY_COORDS.get(key)
    if coords is None:
        # Try geocoding as a fallback
        geocoded = await _geocode_city_israel(city)
        if geocoded is None:
            return (
                "Unknown city. Supported cities: " + ", ".join(sorted(set(CITY_COORDS.keys())))
            )
        coords = geocoded

    lat, lon = coords
    data = await _fetch_open_meteo_forecast(lat, lon)
    if not data or "daily" not in data:
        return "Unable to fetch forecast at this time."

    days = data["daily"]
    dates = days.get("time", [])
    tmin = days.get("temperature_2m_min", [])
    tmax = days.get("temperature_2m_max", [])
    codes = days.get("weathercode", [])

    parts: list[str] = []
    for i in range(min(5, len(dates))):
        code = codes[i] if i < len(codes) else "-"
        parts.append(
            f"{dates[i]}: min {tmin[i]}°C / max {tmax[i]}°C — code {code}"
        )

    return "\n".join(parts)


@mcp.tool()
async def get_alerts_israel(city: str) -> str:
    """Return weather alerts for a city. This basic implementation currently
    does not query the IMS alerts endpoint and instead returns a placeholder.

    To integrate official IMS alerts, replace this implementation with calls
    to the IMS ObservationDataAPI endpoints.
    """
    # Attempt to query IMS if an IMS_ALERTS_URL is provided, otherwise return placeholder.
    ims_url = os.getenv("IMS_ALERTS_URL")
    if ims_url:
        transport = httpx.AsyncHTTPTransport(verify=False)
        async with httpx.AsyncClient(transport=transport, timeout=20.0) as client:
            try:
                # Caller can provide a templated URL that accepts a city parameter, e.g.
                # https://ims.gov.il/your/alerts/endpoint?city={city}
                if "{city}" in ims_url:
                    target = ims_url.replace("{city}", urlencode({"c": city}))
                else:
                    # Fallback: append as query param
                    sep = "&" if "?" in ims_url else "?"
                    target = f"{ims_url}{sep}city={urlencode({})}".replace("%27", "")
                    target = ims_url + ("&" if "?" in ims_url else "?") + f"city={city}"

                resp = await client.get(target)
                resp.raise_for_status()
                return resp.text
            except Exception as e:
                return f"Failed to fetch IMS alerts: {e}. Provide a valid IMS_ALERTS_URL env var to enable." 

    return "No official alerts available via this MCP server. To enable IMS alerts, set the `IMS_ALERTS_URL` environment variable (see README)."


@mcp.tool()
async def query_weather(query: str) -> str:
    """Simple query entrypoint: route natural-language queries to the Israeli
    forecast tool when a supported city is mentioned; otherwise return guidance.
    """
    key = query.strip().lower()
    # check for known city substrings
    for city_key in CITY_COORDS.keys():
        if city_key in key:
            return await get_forecast_israel(city_key)

    # Try simple coordinate parse: "lat, lon"
    parts = [p.strip() for p in query.replace(';', ',').split(',')]
    if len(parts) >= 2:
        try:
            lat = float(parts[-2])
            lon = float(parts[-1])
            return await get_forecast(lat, lon)
        except Exception:
            pass

    return (
        "I don't understand the location. Try 'Jerusalem', 'Tel Aviv', or provide coordinates like '32.07, 35.21'."
    )
from typing import Any, Optional

from mcp.server.fastmcp import FastMCP
from playwright.async_api import async_playwright

mcp = FastMCP("weather-Israel")

FORECAST_BASE_URL = "https://www.weather2day.co.il"

# Maps common city names/aliases to the site's URL slug.
CITY_SLUGS: dict[str, str] = {
    "tel aviv": "tel-aviv", "tel-aviv": "tel-aviv", "telaviv": "tel-aviv",
    "jerusalem": "jerusalem",
    "haifa": "haifa",
    "beer sheva": "beer-sheva", "beersheva": "beer-sheva", "beer-sheva": "beer-sheva",
    "eilat": "eilat",
    "ashdod": "ashdod",
    "netanya": "netanya",
    "rishon lezion": "rishon-lezion", "rishon-lezion": "rishon-lezion", "rishon letzion": "rishon-lezion",
    "bnei brak": "bnei-brak", "bnei-brak": "bnei-brak",
    "ramat gan": "ramat-gan", "ramat-gan": "ramat-gan",
    "holon": "holon",
    "herzliya": "herzliya",
    "raanana": "raanana", "ra'anana": "raanana",
    "rehovot": "rehovot",
    "nazareth": "nazareth",
    "tiberias": "tiberias",
    "mitzpe ramon": "mitzpe-ramon", "mitzpe-ramon": "mitzpe-ramon",
    "petah tikva": "petah-tiqwa", "petah-tikva": "petah-tiqwa", "petach tikva": "petah-tiqwa",
    "ashkelon": "ashqelon", "ashqelon": "ashqelon",
    "kiryat shmona": "kiryat-shmona", "kiryat-shmona": "kiryat-shmona",
    "afula": "afula",
    "dimona": "dimona",
    "arad": "arad",
    "karmiel": "karmiel",
    "nahariya": "nahariya",
    "kfar saba": "kfar-saba", "kfar-saba": "kfar-saba",
    "modiin": "modiin", "modi'in": "modiin",
    "lod": "lod",
    "ramla": "ramla",
}

# Highcharts series names (in Hebrew, as published by the site) that hold the data we need.
MAX_TEMP_SERIES = "מקסימום"
MIN_TEMP_SERIES = "מינימום"
RAIN_SERIES = "משקעים"

DAILY_FORECAST_JS = """
() => {
    const dayEls = Array.from(document.querySelectorAll('.labelDay'));
    const seen = new Set();
    const conditionByDay = {};
    for (const el of dayEls) {
        const day = el.textContent.trim();
        if (seen.has(day)) continue;
        seen.add(day);
        const img = el.previousElementSibling;
        conditionByDay[day] = img && img.title ? img.title : null;
    }

    let categories = null, maxTemps = null, minTemps = null, rain = null;
    const charts = (window.Highcharts ? Highcharts.charts.filter(c => c) : []);
    for (const chart of charts) {
        for (const series of chart.series) {
            if (!series.name) continue;
            if (series.name.includes('%(max)s')) {
                maxTemps = series.data.map(p => p.y);
                categories = chart.xAxis[0].categories;
            } else if (series.name.includes('%(min)s')) {
                minTemps = series.data.map(p => p.y);
            } else if (series.name.includes('%(rain)s')) {
                rain = series.data.map(p => p.y);
            }
        }
        if (maxTemps && minTemps) break;
    }

    return { categories, maxTemps, minTemps, rain, conditionByDay };
}
""" % {"max": MAX_TEMP_SERIES, "min": MIN_TEMP_SERIES, "rain": RAIN_SERIES}


def _resolve_city(city: str) -> Optional[str]:
    return CITY_SLUGS.get(city.strip().lower())


def _supported_cities_message() -> str:
    return "Unknown city. Supported cities: " + ", ".join(sorted(set(CITY_SLUGS.keys())))


async def _scrape_daily_forecast(slug: str) -> dict[str, Any] | None:
    """Load the city's forecast page and pull the daily min/max/rain/condition data.

    Uses Playwright (not a plain HTTP request) because the site renders its forecast
    with client-side JavaScript (Highcharts + Angular); the raw HTML has no usable data.
    Requires the Playwright Chromium browser: `uv run playwright install chromium`.
    """
    url = f"{FORECAST_BASE_URL}/{slug}"
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True, channel="chromium")
            try:
                page = await browser.new_page(ignore_https_errors=True)
                await page.goto(url, timeout=30000, wait_until="networkidle")
                data = await page.evaluate(DAILY_FORECAST_JS)
            finally:
                await browser.close()
    except Exception as e:
        return {"error": str(e)}

    if not data or not data.get("categories") or not data.get("maxTemps"):
        return None

    days = []
    condition_by_day = data.get("conditionByDay") or {}
    for i, day_label in enumerate(data["categories"]):
        days.append(
            {
                "day": day_label,
                "max": data["maxTemps"][i] if i < len(data["maxTemps"]) else None,
                "min": data["minTemps"][i] if data.get("minTemps") and i < len(data["minTemps"]) else None,
                "rain": data["rain"][i] if data.get("rain") and i < len(data["rain"]) else None,
                "condition": condition_by_day.get(day_label),
            }
        )

    # The site lists days from the farthest future date back to today; reverse so
    # today is first, matching the USA tools' "soonest period first" convention.
    days.reverse()
    return {"days": days}


@mcp.tool()
async def get_forecast_in_Israel(city: str) -> str:
    """Get a multi-day weather forecast for an Israeli city.

    Args:
        city: City name (e.g. 'Tel Aviv', 'Jerusalem', 'Haifa')
    """
    slug = _resolve_city(city)
    if slug is None:
        return _supported_cities_message()

    result = await _scrape_daily_forecast(slug)
    if result is None:
        return f"Unable to fetch forecast data for {city}."
    if "error" in result:
        return (
            f"Unable to fetch forecast for {city}: {result['error']}\n"
            "If this mentions a missing browser executable, run: "
            "uv run playwright install chromium"
        )

    lines = []
    for day in result["days"][:5]:
        condition = day["condition"] or "N/A"
        lines.append(
            f"""
        {day["day"]}:
        Temperature: {day["min"]}°C - {day["max"]}°C
        Condition: {condition}
        Rain: {day["rain"]} mm
        """
        )
    return "\n---\n".join(lines)


@mcp.tool()
async def get_alerts_in_Israel(city: str) -> str:
    """Get simple weather alerts for an Israeli city, derived from the forecast
    (heavy rain, extreme heat/cold). This is not the official IMS alert feed -
    IMS's public alert service requires separate access not covered by their
    documented Observation Data API (https://ims.gov.il/he/ObservationDataAPI).

    Args:
        city: City name (e.g. 'Tel Aviv', 'Jerusalem', 'Haifa')
    """
    slug = _resolve_city(city)
    if slug is None:
        return _supported_cities_message()

    result = await _scrape_daily_forecast(slug)
    if result is None:
        return f"Unable to fetch forecast data for {city}."
    if "error" in result:
        return f"Unable to fetch forecast for {city}: {result['error']}"

    alerts = []
    for day in result["days"][:3]:
        if day["rain"] is not None and day["rain"] >= 5:
            alerts.append(f"{day['day']}: Heavy rain expected ({day['rain']} mm)")
        if day["max"] is not None and day["max"] >= 35:
            alerts.append(f"{day['day']}: Extreme heat expected ({day['max']}°C)")
        if day["min"] is not None and day["min"] <= 5:
            alerts.append(f"{day['day']}: Extreme cold expected ({day['min']}°C)")

    if not alerts:
        return f"No notable weather alerts for {city} in the next few days."
    return "\n".join(alerts)


@mcp.tool()
async def get_clothing_advice_in_Israel(city: str) -> str:
    """Suggest what to wear today in an Israeli city, based on today's forecast.

    Args:
        city: City name (e.g. 'Tel Aviv', 'Jerusalem', 'Haifa')
    """
    slug = _resolve_city(city)
    if slug is None:
        return _supported_cities_message()

    result = await _scrape_daily_forecast(slug)
    if result is None or not result["days"]:
        return f"Unable to fetch forecast data for {city}."
    if "error" in result:
        return f"Unable to fetch forecast for {city}: {result['error']}"

    today = result["days"][0]
    max_temp = today["max"]
    rain = today["rain"] or 0

    if max_temp is None:
        return f"Unable to determine today's temperature for {city}."

    if max_temp >= 30:
        advice = "Light, breathable clothing, a hat and sunscreen - it's hot."
    elif max_temp >= 22:
        advice = "A t-shirt or light shirt should be comfortable."
    elif max_temp >= 15:
        advice = "A light jacket or sweater is a good idea."
    else:
        advice = "Wear a warm coat - it's cold."

    if rain >= 1:
        advice += " Bring an umbrella or raincoat, rain is expected."

    return f"{city} today ({today['day']}, {today['condition'] or 'N/A'}): {advice}"


def main():
    print("Israel Weather MCP Server is running")
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

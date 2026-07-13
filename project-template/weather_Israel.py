from contextlib import asynccontextmanager
from typing import Any, Optional

from mcp.server.fastmcp import FastMCP, Image
from playwright.async_api import async_playwright, Browser, Page, Playwright

FORECAST_BASE_URL = "https://www.weather2day.co.il"

# Persistent, visible browser session shared by the open/enter/select tools below,
# so the LLM can drive it across multiple tool calls the way a person would drive
# a browser by hand - one call opens it, later calls keep reusing the same tab.
_playwright: Optional[Playwright] = None
_browser: Optional[Browser] = None
_page: Optional[Page] = None


async def _close_browser_session() -> None:
    global _playwright, _browser, _page
    if _browser is not None:
        await _browser.close()
        _browser = None
        _page = None
    if _playwright is not None:
        await _playwright.stop()
        _playwright = None


@asynccontextmanager
async def _lifespan(_server: FastMCP):
    try:
        yield {}
    finally:
        await _close_browser_session()


mcp = FastMCP("weather-Israel", lifespan=_lifespan)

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


# --- Step-by-step browser tools -------------------------------------------------
# These mirror the manual flow a person follows on weather2day.co.il/forecast:
# open the page, type a city into the search box, click the first suggestion.
# Unlike the scraping helpers above (which open and close their own headless
# browser per call), these tools share one visible browser/page across calls so
# the automation is visible on screen and the LLM can drive it step by step.

SEARCH_INPUT_SELECTOR = "#city_search_forecast"
AUTOCOMPLETE_ITEM_SELECTOR = "#city_search_forecastautocomplete-list > div"
PAGE_CONTENT_SELECTOR = "#page-forecast"

# The site's autocomplete only matches Hebrew city names, so English input is
# translated first. Same city list as CITY_SLUGS above, in Hebrew.
ENGLISH_TO_HEBREW_CITY: dict[str, str] = {
    "tel aviv": "תל אביב", "tel-aviv": "תל אביב", "telaviv": "תל אביב",
    "jerusalem": "ירושלים",
    "haifa": "חיפה",
    "beer sheva": "באר שבע", "beersheva": "באר שבע", "beer-sheva": "באר שבע",
    "eilat": "אילת",
    "ashdod": "אשדוד",
    "netanya": "נתניה",
    "rishon lezion": "ראשון לציון", "rishon-lezion": "ראשון לציון", "rishon letzion": "ראשון לציון",
    "bnei brak": "בני ברק", "bnei-brak": "בני ברק",
    "ramat gan": "רמת גן", "ramat-gan": "רמת גן",
    "holon": "חולון",
    "herzliya": "הרצליה",
    "raanana": "רעננה", "ra'anana": "רעננה",
    "rehovot": "רחובות",
    "nazareth": "נצרת",
    "tiberias": "טבריה",
    "mitzpe ramon": "מצפה רמון", "mitzpe-ramon": "מצפה רמון",
    "petah tikva": "פתח תקווה", "petah-tikva": "פתח תקווה", "petach tikva": "פתח תקווה",
    "ashkelon": "אשקלון", "ashqelon": "אשקלון",
    "kiryat shmona": "קרית שמונה", "kiryat-shmona": "קרית שמונה",
    "afula": "עפולה",
    "dimona": "דימונה",
    "arad": "ערד",
    "karmiel": "כרמיאל",
    "nahariya": "נהריה",
    "kfar saba": "כפר סבא", "kfar-saba": "כפר סבא",
    "modiin": "מודיעין", "modi'in": "מודיעין",
    "lod": "לוד",
    "ramla": "רמלה",
}


def _to_hebrew_city(city: str) -> str:
    return ENGLISH_TO_HEBREW_CITY.get(city.strip().lower(), city)


@mcp.tool()
async def open_weather_forecast_israel() -> str:
    """Open a browser window and navigate to the Israeli weather forecast site.

    Launches a visible Chromium browser (or reuses one already open) and loads
    the city-search page at weather2day.co.il/forecast. Call this first, then
    enter_weather_forecast_city_israel, then select_weather_forecast_city_israel.
    """
    global _playwright, _browser, _page

    if _playwright is None:
        _playwright = await async_playwright().start()
    if _browser is None or not _browser.is_connected():
        _browser = await _playwright.chromium.launch(
            headless=False, channel="chrome", args=["--start-maximized"]
        )
        _page = await _browser.new_page(ignore_https_errors=True, no_viewport=True)

    await _page.goto(f"{FORECAST_BASE_URL}/forecast", wait_until="networkidle", timeout=30000)

    try:
        await _page.locator("#cookie-accept").click(timeout=3000)
    except Exception:
        pass

    return "Opened the weather forecast search page. Ready to enter a city name."


@mcp.tool()
async def enter_weather_forecast_city_israel(city: str) -> str:
    """Type a city name into the forecast page's search box.

    Args:
        city: City name to search for, in Hebrew or English (e.g. 'חיפה' or 'Haifa').
            English names are translated to Hebrew automatically, since the site's
            autocomplete only matches Hebrew.
    """
    if _page is None:
        return "The browser isn't open yet. Call open_weather_forecast_israel first."

    hebrew_city = _to_hebrew_city(city)

    search_box = _page.locator(SEARCH_INPUT_SELECTOR)
    await search_box.click()
    await search_box.fill("")
    await search_box.type(hebrew_city, delay=80)

    try:
        await _page.wait_for_selector(AUTOCOMPLETE_ITEM_SELECTOR, timeout=10000)
    except Exception:
        return f"Typed '{hebrew_city}' but no matching city suggestions appeared."

    return f"Typed '{hebrew_city}' into the search box; city suggestions are now showing."


@mcp.tool()
async def select_weather_forecast_city_israel() -> str:
    """Click the first suggested city in the search dropdown to open its forecast page."""
    if _page is None:
        return "The browser isn't open yet. Call open_weather_forecast_israel first."

    suggestions = _page.locator(AUTOCOMPLETE_ITEM_SELECTOR)
    if await suggestions.count() == 0:
        return "No city suggestions are showing. Call enter_weather_forecast_city_israel first."

    first_suggestion_text = (await suggestions.first.inner_text()).strip()
    async with _page.expect_navigation(wait_until="networkidle", timeout=30000):
        await suggestions.first.click()

    return f"Selected '{first_suggestion_text}'. Its forecast page is now open at {_page.url}."


@mcp.tool()
async def get_weather_forecast_page_content_israel() -> str:
    """Read the text content of the currently open forecast page.

    Call this after open_weather_forecast_israel, enter_weather_forecast_city_israel
    and select_weather_forecast_city_israel have loaded a city's forecast page, so
    the model can answer the user's question directly from the page's own text
    (current conditions, hourly forecast, and climate info) instead of relying on
    pre-parsed fields.
    """
    if _page is None:
        return "The browser isn't open yet. Call open_weather_forecast_israel, enter a city, then select it."

    content_locator = _page.locator(PAGE_CONTENT_SELECTOR)
    if await content_locator.count() == 0:
        content_locator = _page.locator("body")

    text = await content_locator.inner_text()
    lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    cleaned = "\n".join(lines)

    # Drop the cookie-banner/nav boilerplate that precedes the actual page content.
    breadcrumb_marker = "עמוד הבית"
    marker_index = cleaned.find(breadcrumb_marker)
    if marker_index != -1:
        cleaned = cleaned[marker_index:]

    return cleaned[:8000]


@mcp.tool()
async def screenshot_weather_forecast_israel() -> Image:
    """Take a screenshot of the currently open forecast page.

    Lets the model actually see the page (layout, icons, charts) rather than only
    its extracted text. Call this after a city's forecast page is loaded (open ->
    enter -> select).
    """
    if _page is None:
        raise RuntimeError(
            "The browser isn't open yet. Call open_weather_forecast_israel, enter a city, then select it."
        )

    await _page.evaluate("window.scrollTo(0, 0)")
    png_bytes = await _page.screenshot(type="png")
    return Image(data=png_bytes, format="png")


@mcp.tool()
async def close_weather_forecast_israel() -> str:
    """Close the browser window opened by open_weather_forecast_israel.

    Useful once the model is done answering, so browser windows/tabs don't pile up
    across a long conversation with several cities.
    """
    if _browser is None:
        return "No browser is currently open."

    await _close_browser_session()
    return "Closed the browser window."


def main():
    print("Israel Weather MCP Server is running")
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

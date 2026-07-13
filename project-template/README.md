# Weather MCP (USA + Israel, with browser-driven Israel tools)

An MCP host + client + two MCP servers exposing weather tools to an LLM (Gemini).

## Purpose

`weather_USA.py` answers US weather questions the "conventional" way, via a REST API
(the NWS forecast API). `weather_Israel.py` answers Israeli weather questions in a very
different, unconventional way: instead of calling an API, it drives a real Chromium
browser with Playwright against https://www.weather2day.co.il - typing a city into the
site's search box, clicking the matching suggestion, and reading the resulting page like
a person would. (The official IMS API, https://ims.gov.il/he/ObservationDataAPI, only
exposes raw station observations rather than a forecast, and requires a personal token
requested by email - so it isn't used here.)

The project has two ways of getting an Israeli forecast, both exposed as MCP tools:

**One-shot scraping** (a single tool call opens a headless browser, pulls the chart data
via JS, and closes it):
- `get_forecast_in_Israel(city)` - multi-day min/max/rain forecast.
- `get_alerts_in_Israel(city)` - simple heuristic alerts (heavy rain / heat / cold) derived from the forecast.
- `get_clothing_advice_in_Israel(city)` - "what to wear today" advice.

**Step-by-step browser automation** (mirrors the manual flow a person follows on the
site, one MCP tool per step, sharing one *visible* browser window across calls so you can
watch it happen):
- `open_weather_forecast_israel()` - opens a real Chrome window (maximized, cookie banner auto-dismissed) and navigates to the forecast search page.
- `enter_weather_forecast_city_israel(city)` - types the city name into the search box. English names (e.g. `Haifa`) are translated to Hebrew automatically, since the site's own autocomplete only matches Hebrew.
- `select_weather_forecast_city_israel()` - clicks the first autocomplete suggestion, loading that city's forecast page.
- `get_weather_forecast_page_content_israel()` - reads and cleans the now-loaded page's text (current conditions, hourly forecast, city climate notes) so the LLM answers directly from the page's own words instead of pre-parsed fields (a small RAG step).
- `screenshot_weather_forecast_israel()` - takes a screenshot of the loaded page and returns it as an MCP image, so the model can actually *see* the page (Gemini receives it as a real image part, not just text).
- `close_weather_forecast_israel()` - closes the browser window once the model is done with it.

`weather_USA.py` exposes the API-based equivalents:
- `get_forecast_in_USA(lat, lon)`
- `get_alerts_in_USA(state)`

## Setup

```powershell
uv sync
uv run playwright install chromium
```

If `uv sync` fails with `invalid peer certificate: UnknownIssuer` while downloading a Python build (also a NetFree issue - see below), you likely already have a newer Python installed. Check with `uv python list`, then pin to whichever version shows a local path (not `<download available>`), e.g.:

```powershell
uv sync --python 3.14
uv run --python 3.14 playwright install chromium
uv run --python 3.14 python host.py
```

If `playwright install` fails with a certificate error such as `self-signed certificate in certificate chain` (common on networks that use a filtering proxy like NetFree, which installs its own root CA), export the proxy's root CA and point Node at it for the install step only:

```powershell
# Export the NetFree root CAs from the Windows cert store to a PEM bundle once:
$out = "$env:TEMP\netfree-roots.pem"
Get-ChildItem Cert:\LocalMachine\Root | Where-Object { $_.Subject -match "Netfree" } | ForEach-Object {
    "-----BEGIN CERTIFICATE-----" | Add-Content $out
    [Convert]::ToBase64String($_.RawData, 'InsertLineBreaks') | Add-Content $out
    "-----END CERTIFICATE-----" | Add-Content $out
}
$env:NODE_EXTRA_CA_CERTS = $out
uv run playwright install chromium
```

If only the `ffmpeg` component fails to download (chromium itself succeeds), it's safe to ignore - `weather_Israel.py` launches with `channel="chromium"`, which uses the full Chromium build directly and doesn't need `ffmpeg` or the separate headless-shell binary.

Get a free Gemini API key at https://aistudio.google.com/apikey and put it in `.env` (copy `.env.example`):

```
GEMINI_API_KEY=your_gemini_api_key
```

## Run the terminal chat host

```powershell
uv run python host.py
```

This starts both MCP servers as subprocesses and lets Gemini (`gemini-2.5-flash`) call their tools.

### Example questions to try

- "What's the forecast for Chicago?" / "Are there any weather alerts in CA?" - routed to `weather_USA`.
- "מה ללבוש היום בחיפה?" - routed to the one-shot `get_clothing_advice_in_Israel`.
- "מה מזג האוויר עכשיו בתל אביב?" or "open a browser and check the forecast for Jerusalem" - the model chains `open_weather_forecast_israel` → `enter_weather_forecast_city_israel` → `select_weather_forecast_city_israel` → `get_weather_forecast_page_content_israel`, and a real Chrome window will visibly pop up (maximized, no cookie banner), type the city, and click through - answer comes from the page text it just read. English city names are translated to Hebrew automatically before typing.
- "תפתחי דפדפן, תזיני חיפה, תבחרי מהרשימה, ותצלמי מסך - מה את רואה?" - additionally calls `screenshot_weather_forecast_israel`, so Gemini answers from an actual image of the page, not just its text.
- Ask it to close the browser when done ("תסגרי את הדפדפן") to invoke `close_weather_forecast_israel` instead of leaving the window open for the rest of the conversation.

Note: the Gemini free tier is rate-limited (both per-minute and per-day; the daily quota can be as low as 20 requests/day on `gemini-2.5-flash` for some accounts). If a query fails with `RESOURCE_EXHAUSTED`:
- If the error mentions `GenerateRequestsPerMinute...`, wait ~60 seconds and retry.
- If it mentions `GenerateRequestsPerDay...`, that model is done for the day (quota resets at midnight Pacific time). Switch models instead of waiting, by adding to `.env`:
  ```
  GEMINI_MODEL=gemini-2.5-flash-lite
  ```
  (or `gemini-2.0-flash`) - these have a separate quota bucket from `gemini-2.5-flash`.

## Connect from the ChatBox desktop app

1. Install ChatBox: https://chatboxai.app/en/?c=download-windows
2. In Settings, add a model provider (e.g. Gemini) with your API key.
3. Add an MCP server connection using a command like:
   ```
   uv --directory C:\path\to\project-template run python weather_USA.py
   ```
   (add a second MCP connection the same way for `weather_Israel.py`).
4. Start a chat and ask about the weather in a US or Israeli city - ChatBox should invoke the matching tool automatically.

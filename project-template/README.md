# Weather MCP (USA + Israel)

An MCP host + client + two MCP servers exposing weather tools:

- `weather_USA.py` - `get_forecast_in_USA(lat, lon)`, `get_alerts_in_USA(state)` via the NWS API (https://api.weather.gov).
- `weather_Israel.py` - `get_forecast_in_Israel(city)`, `get_alerts_in_Israel(city)`, `get_clothing_advice_in_Israel(city)`. Scrapes https://www.weather2day.co.il with Playwright, since the official IMS API (https://ims.gov.il/he/ObservationDataAPI) only exposes raw station observations (not a forecast) and requires a personal token from ims@ims.gov.il.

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

This starts both MCP servers as subprocesses and lets Gemini (`gemini-2.5-flash`) call their tools, e.g. "What's the forecast for Chicago?" or "מה ללבוש היום בחיפה?".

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

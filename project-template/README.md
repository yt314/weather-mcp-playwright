# Weather MCP (USA + Israel)

An MCP host + client + two MCP servers exposing weather tools:

- `weather_USA.py` - `get_forecast_in_USA(lat, lon)`, `get_alerts_in_USA(state)` via the NWS API (https://api.weather.gov).
- `weather_Israel.py` - `get_forecast_in_Israel(city)`, `get_alerts_in_Israel(city)`, `get_clothing_advice_in_Israel(city)`. Scrapes https://www.weather2day.co.il with Playwright, since the official IMS API (https://ims.gov.il/he/ObservationDataAPI) only exposes raw station observations (not a forecast) and requires a personal token from ims@ims.gov.il.

## Setup

```powershell
uv sync
uv run playwright install chromium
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

Set your Anthropic key in `.env` (copy `.env.example`).

## Run the terminal chat host

```powershell
uv run python host.py
```

This starts both MCP servers as subprocesses and lets Claude call their tools, e.g. "What's the forecast for Chicago?" or "מה ללבוש היום בחיפה?".

## Connect from the ChatBox desktop app

1. Install ChatBox: https://chatboxai.app/en/?c=download-windows
2. In Settings, add a model provider (e.g. Gemini) with your API key.
3. Add an MCP server connection using a command like:
   ```
   uv --directory C:\path\to\project-template run python weather_USA.py
   ```
   (add a second MCP connection the same way for `weather_Israel.py`).
4. Start a chat and ask about the weather in a US or Israeli city - ChatBox should invoke the matching tool automatically.

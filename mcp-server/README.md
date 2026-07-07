# MCP Weather Server

This folder contains an MCP server that exposes weather tools (US + Israel).

Contents
- `weather.py` - MCP server with tools:
  - `get_forecast(latitude, longitude)` - US forecast via NWS
  - `get_alerts(state)` - US alerts via NWS
  - `get_forecast_israel(city)` - Israel forecast (Open-Meteo + geocoding fallback)
  - `get_alerts_israel(city)` - IMS alerts placeholder; enable by setting `IMS_ALERTS_URL` env var

Quick run (from this folder):

PowerShell
```
python weather.py
```

This starts the MCP server on stdio. From the project root you can run the host to connect:

```
cd ..\mcp-client
python host.py
```

To enable IMS alerts integration, set an environment variable `IMS_ALERTS_URL` to a URL that accepts a `city` parameter, for example:

PowerShell
```
$env:IMS_ALERTS_URL = "https://ims.gov.il/your/alerts/endpoint?city={city}"
python weather.py
```

Notes
- The Israeli forecast uses Open-Meteo and Nominatim geocoding for flexible city names.
- If you need full IMS API integration (official endpoints / keys), I can add a concrete implementation once you provide IMS API details.

# weather-mcp-playwright

MCP server & client for weather forecasts — the NWS API for US cities, and Playwright-scraped forecast data for Israeli cities (the official IMS API only exposes raw station observations and requires a personal token). Includes a terminal chat host and ChatBox desktop integration.

## Layout

- [`project-template/`](project-template/) - the current, complete implementation: `weather_USA.py` and `weather_Israel.py` MCP servers, `client.py`, `host.py` (terminal chat), and setup/ChatBox instructions in its own README.
- [`mcp-server/`](mcp-server/) and [`mcp-client/`](mcp-client/) - an earlier version of the same project (US + a simpler Israel forecast via Open-Meteo), kept for reference.

Start with `project-template/README.md` for setup and run instructions.

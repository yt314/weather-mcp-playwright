import shutil
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPClient:
    def __init__(
        self,
        server_script_path: Optional[str] = None,
        *,
        command: Optional[str] = None,
        args: Optional[list[str]] = None,
        env: Optional[dict[str, str]] = None,
        name: Optional[str] = None,
    ):
        """Configure an MCP server connection.

        Either pass ``server_script_path`` to run a local Python script, or pass
        ``command``/``args`` to run an arbitrary stdio server (e.g. an npx package).
        """
        if server_script_path:
            self.command = "python"
            self.args = [server_script_path]
            default_name = Path(server_script_path).stem
        elif command:
            self.command = command
            self.args = args or []
            default_name = name or command
        else:
            raise ValueError("Either server_script_path or command must be provided")

        self.env = env
        self.client_name = (name or default_name).replace("-", "_")
        self.session: Optional[ClientSession] = None
        self.exit_stack = AsyncExitStack()

    async def connect_to_server(self):
        """Connect to the configured MCP server over stdio."""
        # Resolve the executable (e.g. npx -> npx.cmd on Windows).
        command = shutil.which(self.command) or self.command
        server_params = StdioServerParameters(
            command=command, args=self.args, env=self.env
        )

        stdio_transport = await self.exit_stack.enter_async_context(
            stdio_client(server_params)
        )
        self.stdio, self.write = stdio_transport
        self.session = await self.exit_stack.enter_async_context(
            ClientSession(self.stdio, self.write)
        )

        await self.session.initialize()

        response = await self.session.list_tools()
        tools = response.tools
        print("\nConnected to server with tools:", [tool.name for tool in tools])

    async def cleanup(self):
        """Clean up client resources."""
        await self.exit_stack.aclose()

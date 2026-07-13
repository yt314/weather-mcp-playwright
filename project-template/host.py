import asyncio
import base64
import os
from contextlib import AsyncExitStack
from typing import Any

from google import genai
from google.genai import types
from client import MCPClient
from dotenv import load_dotenv

load_dotenv()

_JSON_TYPE_TO_GEMINI = {
    "object": "OBJECT",
    "string": "STRING",
    "number": "NUMBER",
    "integer": "INTEGER",
    "boolean": "BOOLEAN",
    "array": "ARRAY",
}


def _json_schema_to_gemini(schema: dict[str, Any]) -> types.Schema:
    """Convert an MCP tool's JSON Schema (inputSchema) to a Gemini Schema."""
    kwargs: dict[str, Any] = {}
    gemini_type = _JSON_TYPE_TO_GEMINI.get(schema.get("type"))
    if gemini_type:
        kwargs["type"] = gemini_type
    if "description" in schema:
        kwargs["description"] = schema["description"]
    if "properties" in schema:
        kwargs["properties"] = {
            key: _json_schema_to_gemini(value) for key, value in schema["properties"].items()
        }
    if "required" in schema:
        kwargs["required"] = schema["required"]
    if "items" in schema:
        kwargs["items"] = _json_schema_to_gemini(schema["items"])
    return types.Schema(**kwargs)


class ChatHost:
    def __init__(self):
        self.mcp_clients: list[MCPClient] = [
            MCPClient("./weather_USA.py"),
            MCPClient("./weather_Israel.py"),
        ]
        self.tool_clients: dict[str, tuple[MCPClient, str]] = {}
        self.clients_connected = False
        self.exit_stack = AsyncExitStack()
        # For Netfree (self-signed cert in chain)
        self.gemini = genai.Client(
            api_key=os.getenv("GEMINI_API_KEY"),
            http_options=types.HttpOptions(client_args={"verify": False}),
        )
        self.model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    async def connect_mcp_clients(self):
        """Connect all configured MCP clients once."""
        if self.clients_connected:
            return

        for client in self.mcp_clients:
            if client.session is None:
                await client.connect_to_server()

        if not self.mcp_clients:
            raise RuntimeError("No MCP clients are connected")

        self.clients_connected = True

    async def get_available_tools(self) -> types.Tool:
        """Collect tools from all MCP clients and map them back to their owner."""
        await self.connect_mcp_clients()
        self.tool_clients = {}
        function_declarations: list[types.FunctionDeclaration] = []

        for client in self.mcp_clients:
            if client.session is None:
                print(f"Warning: MCP client {client.client_name} is not connected, skipping")
                continue

            try:
                response = await client.session.list_tools()
                for tool in response.tools:
                    exposed_name = f"{client.client_name}__{tool.name}"
                    if exposed_name in self.tool_clients:
                        raise RuntimeError(f"Duplicate tool name detected: {exposed_name}")

                    self.tool_clients[exposed_name] = (client, tool.name)
                    function_declarations.append(
                        types.FunctionDeclaration(
                            name=exposed_name,
                            description=f"[{client.client_name}] {tool.description}",
                            parameters=_json_schema_to_gemini(tool.inputSchema),
                        )
                    )
            except Exception as e:
                print(f"Warning: Failed to get tools from {client.client_name}: {str(e)}")
                continue

        if not function_declarations:
            raise RuntimeError("No tools available from any MCP client")

        return types.Tool(function_declarations=function_declarations)

    async def process_query(self, query: str) -> str:
        """Process a query using Gemini and available tools"""
        contents: list[types.Content] = [
            types.Content(role="user", parts=[types.Part.from_text(text=query)])
        ]
        tool = await self.get_available_tools()
        config = types.GenerateContentConfig(tools=[tool])
        final_text = []

        while True:
            response = self.gemini.models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )

            candidate_content = response.candidates[0].content
            contents.append(candidate_content)

            function_responses = []
            saw_function_call = False

            for part in candidate_content.parts:
                if part.text:
                    final_text.append(part.text)

                if not part.function_call:
                    continue

                saw_function_call = True
                tool_name = part.function_call.name
                tool_args = dict(part.function_call.args or {})

                if tool_name not in self.tool_clients:
                    raise RuntimeError(f"Unknown tool requested by model: {tool_name}")

                client, original_tool_name = self.tool_clients[tool_name]
                if client.session is None:
                    raise RuntimeError(f"MCP client {client.client_name} is not connected")

                result = await client.session.call_tool(original_tool_name, tool_args)
                result_text = "\n".join(
                    block.text for block in result.content if hasattr(block, "text")
                )
                image_parts = [
                    types.Part.from_bytes(
                        data=base64.b64decode(block.data), mime_type=block.mimeType
                    )
                    for block in result.content
                    if getattr(block, "type", None) == "image"
                ]

                final_text.append(f"[Calling tool {tool_name} with args {tool_args}]")
                function_responses.append(
                    types.Part.from_function_response(
                        name=tool_name,
                        response={"result": result_text or "(see attached image)"},
                    )
                )
                # Images can't go inside a function_response's JSON payload, so they're
                # attached as extra parts in the same turn - Gemini sees them alongside
                # the tool result that produced them.
                function_responses.extend(image_parts)

            if not saw_function_call:
                break

            contents.append(types.Content(role="user", parts=function_responses))

        return "\n".join(final_text)

    async def chat_loop(self):
        """Run an interactive chat loop"""
        print("\nMCP Client Started!")
        print("Type your queries or 'quit' to exit.")

        while True:
            try:
                query = input("\nQuery: ").strip()

                if query.lower() == 'quit':
                    break

                response = await self.process_query(query)
                print("\n" + response)

            except Exception as e:
                print(f"\nchat_loop Error: {str(e)}")

    async def cleanup(self):
        """Clean up resources"""
        for client in reversed(self.mcp_clients):
            await client.cleanup()
        await self.exit_stack.aclose()


async def main():
    host = ChatHost()
    try:
        await host.chat_loop()
    finally:
        await host.cleanup()

if __name__ == "__main__":
    asyncio.run(main())

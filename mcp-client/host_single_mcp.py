import asyncio
from contextlib import AsyncExitStack
from typing import Any

import httpx

from anthropic import Anthropic
from client import MCPClient
from dotenv import load_dotenv

load_dotenv()


class ChatHost:
    def __init__(self):
        self.weather_mcp_client = MCPClient("../mcp-server/weather.py")
        self.client_connected = False 
        self.exit_stack = AsyncExitStack()
        # self.anthropic = Anthropic()
        # For Netfree
        transport = httpx.HTTPTransport(verify=False)
        self.anthropic = Anthropic(http_client=httpx.Client(transport=transport))

    async def connect_mcp_client(self):
        """Connect the configured MCP client once."""
        if self.client_connected:
            return

        if self.weather_mcp_client.session is None:
            await self.weather_mcp_client.connect_to_server()

        if not self.weather_mcp_client:
            raise RuntimeError("Weather MCP client is not connected")

        self.client_connected = True

    async def get_available_tools(self) -> dict[str, Any]:
        """Collect tools from MCP client."""
        await self.connect_mcp_client()
        available_tools: dict[str, Any] = []

        if self.weather_mcp_client.session is None:
            raise RuntimeError("MCP client is not connected")

        response = await self.weather_mcp_client.session.list_tools()
        for tool in response.tools:
            available_tools.append(
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.inputSchema,
                }
            )

        return available_tools


    async def process_query(self, query: str) -> str:
        """Process a query using Claude and available tools"""
        messages = [{"role": "user", "content": query}]
        available_tools = await self.get_available_tools()
        
        response = self.anthropic.messages.create(
            model="claude-haiku-4-5",
            max_tokens=1000,
            messages=messages,
            tools=available_tools
        )
        
        final_text = []
        
        assistant_message_content = []
        for content in response.content:
            if content.type == 'text':
                final_text.append(content.text)
                assistant_message_content.append(content)
            elif content.type == 'tool_use':
                tool_name = content.name
                tool_args = content.input

                
                result = await self.weather_mcp_client.session.call_tool(tool_name, tool_args)
                final_text.append(f"[Calling tool {tool_name} with args {tool_args}]")
                
                assistant_message_content.append(content)
                messages.append({
                    "role":"assistant",
                    "content":assistant_message_content
                })
                messages.append({
                    "role":"user",
                    "content":[
                        {
                            "type":"tool_result",
                            "tool_use_id": content.id,
                            "content": result.content
                        }
                    ]
                })
                
                response = self.anthropic.messages.create(
                    model="claude-haiku-4-5",
                    max_tokens=1000,
                    messages=messages,
                    tools=available_tools
                )
                
                final_text.append(response.content[0].text)
                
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
        await self.weather_mcp_client.cleanup()
        await self.exit_stack.aclose()
        
        
async def main():
    host = ChatHost()
    try:
        await host.chat_loop()
    finally:
        await host.cleanup()
        
if __name__ == "__main__":
    asyncio.run(main())

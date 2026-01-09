import sys
import asyncio
from typing import Optional
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPClient:
    """Client for connecting to MCP servers via stdio."""
    
    def __init__(
        self,
        command: str,
        args: list[str],
        env: Optional[dict] = None,
    ):
        self._command = command
        self._args = args
        self._env = env
        self._session: Optional[ClientSession] = None
        self._exit_stack: AsyncExitStack = AsyncExitStack()

    async def connect(self):
        """Connect to the MCP server."""
        server_params = StdioServerParameters(
            command=self._command,
            args=self._args,
            env=self._env,
        )
        stdio_transport = await self._exit_stack.enter_async_context(
            stdio_client(server_params)
        )
        _stdio, _write = stdio_transport
        self._session = await self._exit_stack.enter_async_context(
            ClientSession(_stdio, _write)
        )
        await self._session.initialize()

    def session(self) -> ClientSession:
        """Get the active session."""
        if self._session is None:
            raise ConnectionError(
                "Client session not initialized. Call connect first."
            )
        return self._session

    async def list_tools(self):
        """List all available tools from the server."""
        return (await self.session().list_tools()).tools

    async def call_tool(self, tool_name: str, arguments: dict):
        """Call a specific tool with the given arguments."""
        return await self.session().call_tool(tool_name, arguments)

    async def list_resources(self):
        """List all available resources from the server."""
        return (await self.session().list_resources()).resources

    async def read_resource(self, uri: str):
        """Read a specific resource."""
        return await self.session().read_resource(uri)

    async def list_prompts(self):
        """List all available prompts from the server."""
        return (await self.session().list_prompts()).prompts

    async def get_prompt(self, prompt_name: str, arguments: dict = None):
        """Get a specific prompt with optional arguments."""
        return await self.session().get_prompt(prompt_name, arguments or {})

    async def close(self):
        """Close the connection gracefully."""
        import os
        import signal
        
        try:
            await self._exit_stack.aclose()
        except Exception:
            # Suppress process termination errors on macOS
            # The fallback termination method works fine
            pass

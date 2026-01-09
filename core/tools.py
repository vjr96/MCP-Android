import json
import asyncio
from typing import Optional, Literal, List
from mcp.types import CallToolResult, Tool, TextContent
from mcp_client import MCPClient
from anthropic.types import Message, ToolResultBlockParam


class ToolManager:
    """Manager for executing tools across multiple MCP clients."""
    
    @classmethod
    async def get_all_tools(cls, clients: dict[str, MCPClient]) -> list[Tool]:
        """Gets all tools from the provided clients."""
        tools = []
        for client in clients.values():
            tool_models = await client.list_tools()
            tools += [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.inputSchema,
                }
                for t in tool_models
            ]
        return tools

    @classmethod
    async def _find_client_with_tool(
        cls, clients: list[MCPClient], tool_name: str
    ) -> Optional[MCPClient]:
        """Finds the first client that has the specified tool."""
        for client in clients:
            tools = await client.list_tools()
            tool = next((t for t in tools if t.name == tool_name), None)
            if tool:
                return client
        return None

    @classmethod
    def _build_tool_result_part(
        cls,
        tool_use_id: str,
        text: str,
        status: Literal["success"] | Literal["error"],
    ) -> ToolResultBlockParam:
        """Builds a tool result part dictionary."""
        return {
            "tool_use_id": tool_use_id,
            "type": "tool_result",
            "content": text,
            "is_error": status == "error",
        }

    @classmethod
    def _can_run_in_parallel(cls, tool_name: str) -> bool:
        """
        Determine if a tool can be run in parallel with others.
        
        Read-only tools can run in parallel, but write operations should be sequential.
        """
        readonly_tools = {
            "get_ui_hierarchy",
            "analyze_screen", 
            "get_device_info",
            "list_devices",
            "check_device_connected",
            "check_app_responding",
            "detect_crash"
        }
        return tool_name in readonly_tools

    @classmethod
    async def _execute_single_tool(
        cls, 
        clients: dict[str, MCPClient], 
        tool_request, 
        execution_session=None
    ) -> ToolResultBlockParam:
        """Execute a single tool request."""
        tool_use_id = tool_request.id
        tool_name = tool_request.name
        tool_input = tool_request.input
        
        # Intercept take_screenshot to use session path
        if tool_name == "take_screenshot" and execution_session:
            screenshot_path = execution_session.get_screenshot_path()
            tool_input = {"output_path": screenshot_path}

        client = await cls._find_client_with_tool(
            list(clients.values()), tool_name
        )

        if not client:
            return cls._build_tool_result_part(
                tool_use_id, "Could not find that tool", "error"
            )

        try:
            tool_output: CallToolResult | None = await client.call_tool(
                tool_name, tool_input
            )
            items = []
            if tool_output:
                items = tool_output.content
            content_list = [
                item.text for item in items if isinstance(item, TextContent)
            ]
            # Return plain text, not JSON - agent needs readable output
            content_text = "\n".join(content_list) if content_list else "No result"
            return cls._build_tool_result_part(
                tool_use_id,
                content_text,
                "error" if tool_output and tool_output.isError else "success",
            )
        except Exception as e:
            error_message = f"Error executing tool '{tool_name}': {e}"
            print(error_message)
            return cls._build_tool_result_part(
                tool_use_id,
                json.dumps({"error": error_message}),
                "error",
            )

    @classmethod
    async def execute_tool_requests(
        cls, clients: dict[str, MCPClient], message: Message, execution_session=None
    ) -> List[ToolResultBlockParam]:
        """
        Execute tool requests with intelligent batching.
        
        Read-only tools are executed in parallel for speed.
        Write operations are executed sequentially for safety.
        """
        tool_requests = [
            block for block in message.content if block.type == "tool_use"
        ]
        
        if not tool_requests:
            return []
        
        # Group tools by whether they can run in parallel
        parallel_groups = []
        current_batch = []
        
        for request in tool_requests:
            can_parallel = cls._can_run_in_parallel(request.name)
            
            if can_parallel:
                current_batch.append(request)
            else:
                # Flush current batch before write operation
                if current_batch:
                    parallel_groups.append(("parallel", current_batch))
                    current_batch = []
                # Add write operation as sequential
                parallel_groups.append(("sequential", [request]))
        
        # Flush remaining batch
        if current_batch:
            parallel_groups.append(("parallel", current_batch))
        
        # Execute groups
        tool_result_blocks = []
        for group_type, requests in parallel_groups:
            if group_type == "parallel" and len(requests) > 1:
                # Execute in parallel
                print(f"⚡ Executing {len(requests)} tools in parallel...")
                tasks = [
                    cls._execute_single_tool(clients, req, execution_session)
                    for req in requests
                ]
                results = await asyncio.gather(*tasks)
                tool_result_blocks.extend(results)
            else:
                # Execute sequentially
                for request in requests:
                    result = await cls._execute_single_tool(clients, request, execution_session)
                    tool_result_blocks.append(result)
        
        return tool_result_blocks

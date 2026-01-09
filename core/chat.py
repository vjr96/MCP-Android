from typing import List
from anthropic.types import Message
from core.tools import ToolManager
from core.session import ExecutionSession
from mcp_client import MCPClient
from config import AIConfig
import time
import json


def format_message_for_display(message) -> str:
    """
    Format an AI message for console display.
    Works with both Claude Message objects and Gemini SimpleMessage objects.
    
    Args:
        message: Message from AI (Claude or Gemini)
        
    Returns:
        Formatted string
    """
    output = []
    
    for block in message.content:
        if hasattr(block, 'type'):
            if block.type == "text":
                output.append(block.text)
            elif block.type == "tool_use":
                output.append(f"\n[Using tool: {block.name}]")
            
    return "\n".join(output) if output else ""


class ChatSession:
    """Manages a chat session with AI (Claude or Gemini) and MCP tools."""
    
    def __init__(self, clients: dict[str, MCPClient], project_root: str = None):
        self.clients = clients
        self.messages: List[dict] = []
        self.tools: List[dict] = []
        self.execution_session = ExecutionSession(project_root)
        self.ai_provider = AIConfig.get_provider()  # Auto-detect provider
        
        # Import the appropriate chat function
        if self.ai_provider == "gemini":
            from core.gemini import chat_with_gemini
            self.chat_function = chat_with_gemini
            print("🤖 Using Gemini AI")
        else:
            from core.claude import chat_with_claude
            self.chat_function = chat_with_claude
            print("🤖 Using Claude AI")
        
    async def initialize(self):
        """Initialize the session by loading tools."""
        self.tools = await ToolManager.get_all_tools(self.clients)
        
    async def send_message(self, user_message: str) -> str:
        """
        Send a message and handle the response.
        
        Args:
            user_message: The user's message
            
        Returns:
            AI's response text
        """
        # Log user message
        self.execution_session.log_message("user", user_message)
        
        # Add message to history
        self.messages.append({
            "role": "user",
            "content": user_message
        })
        
        # Keep last 4 messages (user task + 1 exchange) so agent remembers goal
        # But prune tool results aggressively to save tokens
        if len(self.messages) > 4:
            # Keep first user message (the task) + last 3 messages
            self.messages = [self.messages[0]] + self.messages[-3:]
        
        # Initial request to AI (Claude or Gemini)
        response = await self.chat_function(
            messages=self.messages,
            tools=self.tools
        )
        
        # Track tools executed for reporting
        tools_executed = []
        
        # Track recent tool calls to detect loops
        recent_tool_calls = []  # Format: [(tool_name, input, result), ...]
        max_same_tool_repeats = 4  # Increased for more exploration tolerance
        
        # Handle tool use loop
        while response.stop_reason == "tool_use":
            # Add assistant response to history
            self.messages.append({
                "role": "assistant",
                "content": response.content
            })
            
            # Log which tools are being called
            for block in response.content:
                if hasattr(block, 'type') and block.type == "tool_use":
                    tools_executed.append({
                        "name": block.name,
                        "input": block.input
                    })
                    print(f"\n🔧 Executing: {block.name}({block.input})")
                    
                    # Start timing
                    start_time = time.time()
            
            # Execute tools
            tool_results = await ToolManager.execute_tool_requests(
                self.clients, response, self.execution_session
            )
            
            # Log tool execution with timing and check for loops
            duration = time.time() - start_time
            for i, block in enumerate(response.content):
                if hasattr(block, 'type') and block.type == "tool_use":
                    # Get result
                    if len(tool_results) > i:
                        result = tool_results[i]
                        if isinstance(result, dict):
                            result_content = result.get('content', 'No result')
                        elif hasattr(result, 'content'):
                            result_content = result.content
                        else:
                            result_content = str(result)
                    else:
                        result_content = "No result"
                    
                    # Check if this is a problematic loop
                    # A loop is bad if: same tool + same input + same result (no progress)
                    tool_signature = (block.name, str(block.input))
                    recent_same_calls = [
                        call for call in recent_tool_calls[-5:] 
                        if call[0] == tool_signature[0] and call[1] == tool_signature[1]
                    ]
                    
                    # Special handling for analyze_screen - only loop if CONSECUTIVE calls
                    if block.name == "analyze_screen":
                        # Check if last N calls were ALL analyze_screen with same result
                        consecutive_analyze = True
                        if len(recent_tool_calls) >= max_same_tool_repeats:
                            for i in range(1, max_same_tool_repeats + 1):
                                past_call = recent_tool_calls[-i]
                                if past_call[0] != "analyze_screen":
                                    consecutive_analyze = False
                                    break
                        else:
                            consecutive_analyze = False
                        
                        if not consecutive_analyze:
                            # Not consecutive analyze_screen, skip loop detection
                            pass
                        elif len(recent_same_calls) >= max_same_tool_repeats:
                            # Consecutive analyze_screen calls - check for loop
                            error_keywords = ['Error', 'error', 'failed', 'Failed', 'No such file']
                            has_error = any(keyword in str(result_content) for keyword in error_keywords)
                            
                            if not has_error:
                                results_are_same = all(
                                    str(call[2])[:200] == str(result_content)[:200] 
                                    for call in recent_same_calls
                                )
                            else:
                                results_are_same = False
                            
                            if results_are_same:
                                print(f"\n⚠️ LOOP DETECTED: {block.name} called {len(recent_same_calls)+1} times consecutively with same result")
                                print(f"   Result keeps being: {str(result_content)[:100]}...")
                                
                                # Check if we've tried vision already
                                recent_vision = any(
                                    call[0] == "get_screen" and "use_vision" in str(call[1]) and "True" in str(call[1])
                                    for call in recent_tool_calls[-10:]
                                )
                                
                                if not recent_vision:
                                    print(f"   💡 HINT: Try get_screen(use_vision=True) to see visual elements not in XML")
                                    loop_message = f"The XML hierarchy isn't showing enough information. I should try get_screen with use_vision=True to see the visual layout."
                                    # Don't return yet - let agent try vision first
                                    # Just add hint to conversation
                                    recent_tool_calls = [c for c in recent_tool_calls if c[0] != "get_screen"]
                                else:
                                    print(f"   Breaking loop and returning to user...")
                                    loop_message = f"I've tried both XML and vision but the screen isn't responding. The action may not have worked."
                                    self.messages.append({
                                        "role": "assistant",
                                        "content": [{"type": "text", "text": loop_message}]
                                    })
                                    return loop_message
                    
                    # For non-analyze_screen tools, use original logic
                    elif len(recent_same_calls) >= max_same_tool_repeats:
                        # Check if results are different (ignore errors as "different")
                        error_keywords = ['Error', 'error', 'failed', 'Failed', 'No such file']
                        has_error = any(keyword in str(result_content) for keyword in error_keywords)
                        
                        if not has_error:
                            results_are_same = all(
                                str(call[2])[:200] == str(result_content)[:200] 
                                for call in recent_same_calls
                            )
                        else:
                            results_are_same = False  # Errors don't count as "same result"
                        
                        if results_are_same:
                            print(f"\n⚠️ LOOP DETECTED: {block.name} called {len(recent_same_calls)+1} times with same result")
                            print(f"   Result keeps being: {str(result_content)[:100]}...")
                            
                            # Special hint for find_and_tap failures with "Not in hierarchy"
                            if block.name == "find_and_tap" and "not found" in str(result_content).lower():
                                print(f"   💡 HINT: Element visible but not in XML → use vision_tap() instead")
                                loop_message = f"I tried find_and_tap multiple times but '{block.input.get('text', 'element')}' is not in the XML hierarchy. However, it may be visible on screen. I should use vision_tap('{block.input.get('text', 'element')}') to locate and tap it using visual recognition."
                            else:
                                print(f"   Breaking loop and returning to user...")
                                loop_message = f"I called {block.name} multiple times but the screen/result isn't changing. The action may not have worked as expected. Let me try a different approach or provide you with the current state so you can guide me."
                            
                            self.messages.append({
                                "role": "assistant",
                                "content": [{"type": "text", "text": loop_message}]
                            })
                            return loop_message
                    
                    # Track this call with its result
                    recent_tool_calls.append((block.name, str(block.input), result_content))
                    
                    self.execution_session.log_action(
                        tool_name=block.name,
                        input_params=block.input,
                        result=str(result_content)[:500],
                        duration=duration / len([b for b in response.content if hasattr(b, 'type') and b.type == "tool_use"])
                    )
            
            # Show tool results
            for result in tool_results:
                if isinstance(result, dict):
                    content = result.get('content', '')
                    if content:
                        print(f"   ✅ Result: {content}")
                elif hasattr(result, 'content'):
                    print(f"   ✅ Result: {result.content}")
            
            # Add tool results to history
            self.messages.append({
                "role": "user",
                "content": tool_results
            })
            
            # ✨ UI context update removed - handled by MCP tools directly
            
            # Continue conversation with AI
            response = await self.chat_function(
                messages=self.messages,
                tools=self.tools
            )
        
        # Show summary of tools used
        if tools_executed:
            print(f"\n📊 Tools used in this interaction: {len(tools_executed)}")
            for i, tool in enumerate(tools_executed, 1):
                print(f"   {i}. {tool['name']}")
        else:
            print("\n⚠️ WARNING: No tools were executed!")
        
        # Add final response to history
        self.messages.append({
            "role": "assistant",
            "content": response.content
        })
        
        # Log assistant response
        response_text = format_message_for_display(response)
        self.execution_session.log_message("assistant", response_text)
        
        return response_text
    
    def clear_history(self):
        """Clear the message history."""
        self.messages = []
    
    def close_session(self):
        """Close the execution session and generate report."""
        self.execution_session.close()

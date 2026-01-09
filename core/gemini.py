"""
Gemini AI client for Android automation with vision support.
"""
import os
import re
import base64
from typing import Dict, Any, List
from PIL import Image
import google.generativeai as genai  # Deprecated but still works


class SimpleContentBlock:
    """Simple content block compatible with Anthropic format."""
    def __init__(self, block_type: str, content: Any):
        self.type = block_type
        if block_type == "text":
            # Handle both dict and string content
            if isinstance(content, dict):
                self.text = content.get("text", "")
            else:
                self.text = content
        elif block_type == "tool_use":
            # Handle tool_use content
            if isinstance(content, dict):
                self.id = content.get("id", "")
                self.name = content.get("name", "")
                self.input = content.get("input", {})
            else:
                self.id = ""
                self.name = ""
                self.input = {}


class SimpleMessage:
    """Simple message class compatible with Anthropic Message format."""
    def __init__(self, content_blocks: list):
        # Convert all blocks to SimpleContentBlock objects
        self.content = []
        for block in content_blocks:
            if isinstance(block, dict):
                # Create SimpleContentBlock from dict
                self.content.append(
                    SimpleContentBlock(block.get("type", "text"), block)
                )
            elif isinstance(block, SimpleContentBlock):
                # Already a SimpleContentBlock
                self.content.append(block)
            else:
                # Unknown type - skip or convert to text
                print(f"⚠️ Unknown content block type: {type(block)}")
        
        self.stop_reason = None
        self.model = None
        self.id = None
        self.type = None
        self.role = None
        self.usage = None


def load_image_for_gemini(image_path: str):
    """Load image using PIL for Gemini"""
    return Image.open(image_path)


def load_image_as_base64(image_path: str) -> str:
    """Load image and encode as base64"""
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode('utf-8')


def get_model():
    """Get or initialize Gemini model with fallback"""
    from config import GeminiConfig
    from core.system_prompts import get_system_prompt
    
    global _model, _model_tested
    
    if _model is None or not _model_tested:
        api_key = GeminiConfig.get_api_key()
        if not api_key:
            raise ValueError("GOOGLE_API_KEY not configured")
        
        genai.configure(api_key=api_key)
        
        model_name = GeminiConfig.get_model()
        
        # Get e-commerce system prompt
        system_instruction = get_system_prompt("ecommerce")
        
        try:
            _model = genai.GenerativeModel(
                model_name,
                system_instruction=system_instruction
            )
            _model_tested = True
        except Exception as e:
            # Try fallback
            fallback = GeminiConfig.get_fallback_model()
            print(f"⚠️ Model {model_name} not available")
            print(f"   Falling back to: {fallback}")
            _model = genai.GenerativeModel(
                fallback,
                system_instruction=system_instruction
            )
            _model_tested = True
    
    return _model


# Global model instance
_model = None
_model_tested = False


def convert_tools_to_gemini_format(mcp_tools: list) -> list:
    """
    Convert MCP tools format to Gemini function declarations.
    
    Gemini uses the google.generativeai library which expects:
    - Simple dict format with name, description, parameters
    - Parameters should NOT include "type": "object" at root level
    - Just provide properties and required fields
    """
    gemini_tools = []
    
    for tool in mcp_tools:
        # Get input schema
        input_schema = tool.get("inputSchema", {})
        
        # Build parameters in Gemini format
        if not input_schema or not isinstance(input_schema, dict):
            # No parameters - provide empty dict
            parameters = {}
        else:
            # Extract properties and required, simplify complex schemas
            parameters = {}
            if "properties" in input_schema:
                # Simplify properties - only keep basic types
                simplified_props = {}
                for prop_name, prop_def in input_schema["properties"].items():
                    if isinstance(prop_def, dict):
                        # Keep only essential fields
                        simple_prop = {}
                        if "type" in prop_def:
                            simple_prop["type"] = prop_def["type"]
                        if "description" in prop_def:
                            simple_prop["description"] = prop_def["description"]
                        simplified_props[prop_name] = simple_prop
                parameters["properties"] = simplified_props
            if "required" in input_schema:
                parameters["required"] = input_schema["required"]
        
        gemini_tool = {
            "name": tool.get("name"),
            "description": tool.get("description", ""),
        }
        
        # Only add parameters if not empty
        if parameters:
            gemini_tool["parameters"] = parameters
        
        gemini_tools.append(gemini_tool)
    
    return gemini_tools


def convert_messages_to_gemini_format(messages: list, include_images: bool = True) -> tuple:
    """
    Convert Anthropic-style messages to Gemini chat format.
    
    Returns:
        tuple: (history, current_message)
        - history: list of past messages for context
        - current_message: the current user message (may include image)
    
    Note: Only the LATEST screenshot from recent messages is included with current_message.
    Only considers screenshots from the last 5 messages to avoid using old screenshots.
    """
    history = []
    current_message = ""
    latest_screenshot_path = None
    latest_screenshot_timestamp = 0
    
    # Only look for screenshots in the last 5 messages (recent context only)
    recent_messages = messages[-5:] if len(messages) > 5 else messages
    
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        
        # Extract text content and images
        if isinstance(content, list):
            # Content is array of content blocks
            text_parts = []
            message_parts = []
            
            for block in content:
                if isinstance(block, dict):
                    if block.get("type") == "text":
                        text_parts.append(block.get("text", ""))
                    elif block.get("type") == "tool_result":
                        # Tool result - check if it contains a screenshot path
                        tool_name = block.get("tool_use_id", "")
                        result = block.get("content", "")
                        
                        # Check if result contains a screenshot path
                        # ONLY if this message is in the recent messages window
                        if include_images and msg in recent_messages:
                            result_str = str(result)
                            # Look for .png or .jpg paths
                            path_match = re.search(r'([\/\w\-\.]+\.(png|jpg|jpeg))', result_str, re.IGNORECASE)
                            if path_match:
                                potential_path = path_match.group(1)
                                if os.path.exists(potential_path):
                                    # Check file timestamp - only use if it's newer
                                    file_timestamp = os.path.getmtime(potential_path)
                                    if file_timestamp > latest_screenshot_timestamp:
                                        latest_screenshot_path = potential_path
                                        latest_screenshot_timestamp = file_timestamp
                        
                        text_parts.append(f"[Tool {tool_name} result: {result}]")
                    elif block.get("type") == "tool_use":
                        # Tool use request - format as text
                        tool_name = block.get("name", "unknown")
                        tool_input = block.get("input", {})
                        text_parts.append(f"[Calling {tool_name} with {tool_input}]")
            
            content_text = "\n".join(text_parts)
        else:
            content_text = str(content)
        
        # Gemini uses 'user' and 'model' roles
        gemini_role = "user" if role == "user" else "model"
        
        if msg == messages[-1]:
            # Last message is the current one
            current_message = content_text
        else:
            # Add to history
            history.append({
                "role": gemini_role,
                "parts": [content_text]
            })
    
    # If we have a screenshot and it's recent, include it with current message
    if latest_screenshot_path and include_images:
        # Try to load the image
        try:
            if os.path.exists(latest_screenshot_path):
                print(f"📸 Using screenshot: {latest_screenshot_path}")
                image = load_image_for_gemini(latest_screenshot_path)
                # Return multipart message with image
                return history, [current_message, image]
        except Exception as e:
            print(f"⚠️ Could not load screenshot: {e}")
    
    return history, current_message


def convert_gemini_response_to_anthropic_format(response) -> Dict[str, Any]:
    """
    Convert Gemini response to Anthropic Message format.
    
    Gemini response has:
    - text: the generated text (only if no function calls)
    - function_calls: list of function calls to make
    
    Anthropic Message has:
    - content: list of content blocks
    - stop_reason: why it stopped
    - usage: token counts
    """
    content_blocks = []
    
    # Extract all parts (text and function calls)
    has_function_calls = False
    if hasattr(response, 'candidates') and response.candidates:
        for candidate in response.candidates:
            if hasattr(candidate.content, 'parts'):
                for part in candidate.content.parts:
                    # Check for text first
                    if hasattr(part, 'text') and part.text:
                        content_blocks.append({
                            "type": "text",
                            "text": part.text
                        })
                    # Check for function call
                    elif hasattr(part, 'function_call') and part.function_call:
                        has_function_calls = True
                        fc = part.function_call
                        print(f"🔧 Gemini wants to call: {fc.name}({dict(fc.args)})")
                        # Convert to Anthropic tool_use format
                        content_blocks.append({
                            "type": "tool_use",
                            "id": f"gemini_{fc.name}",
                            "name": fc.name,
                            "input": dict(fc.args)
                        })
    
    # Determine stop reason
    stop_reason = "end_turn"
    if has_function_calls:
        stop_reason = "tool_use"
    
    # If no content blocks, add empty text
    if not content_blocks:
        content_blocks.append({
            "type": "text",
            "text": ""
        })
    
    # Create response object compatible with Anthropic format
    response_obj = SimpleMessage(content_blocks)
    response_obj.stop_reason = stop_reason
    response_obj.model = response.model if hasattr(response, 'model') else "gemini"
    response_obj.id = "gemini_response"
    response_obj.type = "message"
    response_obj.role = "assistant"
    response_obj.usage = {"input_tokens": 0, "output_tokens": 0}
    
    return response_obj


async def chat_with_gemini(
    messages: list,
    tools: list,
    max_tokens: int = None,
    model: str = None
) -> Dict[str, Any]:
    """
    Send a chat message to Gemini with tools.
    
    Args:
        messages: List of message dictionaries (Anthropic format)
        tools: List of available tools (MCP format)
        max_tokens: Maximum tokens for response (uses config default if None)
        model: Model name override (optional)
        
    Returns:
        Response in Anthropic Message format for compatibility
    """
    from config import MCPConfig
    
    # Get model instance
    model_instance = get_model()
    
    # Convert tools to Gemini format
    gemini_tools = convert_tools_to_gemini_format(tools) if tools else []
    
    # Convert messages to Gemini format
    history, current_message = convert_messages_to_gemini_format(messages)
    
    # Create generation config
    generation_config = {}
    if max_tokens:
        generation_config["max_output_tokens"] = max_tokens
    
    # Start chat with history
    chat = model_instance.start_chat(history=history)
    
    # Generate response with tools
    try:
        if gemini_tools:
            response = chat.send_message(
                current_message,
                generation_config=generation_config,
                tools=gemini_tools
            )
        else:
            response = chat.send_message(
                current_message,
                generation_config=generation_config
            )
        
        # Convert to Anthropic format
        return convert_gemini_response_to_anthropic_format(response)
        
    except Exception as e:
        error_msg = str(e)
        print(f"❌ Gemini API error: {e}")
        
        # Check for MALFORMED_FUNCTION_CALL
        if "MALFORMED_FUNCTION_CALL" in error_msg:
            print("⚠️ Gemini tried to call a function with invalid parameters")
            print("💡 LIKELY CAUSE: Context window or output complexity")
            print("\n🔄 AUTO-FIX: Drastically simplifying and retrying...\n")
            
            # Truncate the last tool result AGGRESSIVELY
            if messages and len(messages) > 0:
                last_msg = messages[-1]
                if isinstance(last_msg.get('content'), list):
                    for block in last_msg['content']:
                        if isinstance(block, dict) and block.get('type') == 'tool_result':
                            # AGGRESSIVE truncation to 300 chars
                            content = str(block.get('content', ''))
                            if len(content) > 300:
                                # Keep only critical info - first 300 chars
                                block['content'] = content[:300] + "\n[Truncated]"
                                print(f"   ✂️ Truncated tool result from {len(content)} to 300 chars")
                
                # Retry with heavily truncated message
                try:
                    print("   🔁 Retrying with minimal output...\n")
                    history, current_message = convert_messages_to_gemini_format(messages)
                    chat_retry = model_instance.start_chat(history=history)
                    
                    # Ultra-simple guidance
                    retry_message = current_message + "\n\n[Use simplest tool call possible]"
                    
                    if gemini_tools:
                        response = chat_retry.send_message(
                            retry_message,
                            generation_config=generation_config,
                            tools=gemini_tools
                        )
                    else:
                        response = chat_retry.send_message(
                            retry_message,
                            generation_config=generation_config
                        )
                    
                    print("   ✅ Retry successful!\n")
                    return convert_gemini_response_to_anthropic_format(response)
                    
                except Exception as retry_error:
                    print(f"   ❌ Retry also failed: {retry_error}")
                    print("   → Returning simplified text response\n")
                    # Return a simple text-only response to break the loop
                    from core.gemini import SimpleMessage, SimpleContentBlock
                    simple_response = SimpleMessage([
                        SimpleContentBlock("text", {"text": "I encountered an issue processing the screen. Let me analyze again with a fresh approach."})
                    ])
                    simple_response.stop_reason = "end_turn"
                    return simple_response
        
        raise

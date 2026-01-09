import os
from anthropic import Anthropic
from anthropic.types import Message
from config import ClaudeConfig

# Initialize Anthropic client - will be set when needed
_client = None
_current_model = None
_model_tested = False


def get_client() -> Anthropic:
    """Get or create the Anthropic client."""
    global _client
    if _client is None:
        api_key = ClaudeConfig.get_api_key()
        if not api_key:
            key_var = "ANTHROPIC_AUTH_TOKEN" if ClaudeConfig.use_corporate_proxy() else "ANTHROPIC_API_KEY"
            raise ValueError(
                f"{key_var} not found in environment. "
                "Please set it in your .env file"
            )
        
        # Create client with base_url for corporate proxy or default for direct API
        base_url = ClaudeConfig.get_base_url()
        if base_url:
            print(f"🏢 Using corporate LiteLLM proxy: {base_url}")
            _client = Anthropic(api_key=api_key, base_url=base_url)
        else:
            _client = Anthropic(api_key=api_key)
    
    return _client


def get_model() -> str:
    """
    Get the Claude model to use, with automatic fallback.
    Tests the default model on first use and falls back if needed.
    """
    global _current_model, _model_tested
    
    if _current_model is not None:
        return _current_model
    
    # First try: default model (Sonnet)
    default_model = ClaudeConfig.get_default_model()
    
    if not _model_tested:
        # Test if model is available
        try:
            client = get_client()
            # Make a minimal test request
            client.messages.create(
                model=default_model,
                max_tokens=10,
                messages=[{"role": "user", "content": "test"}]
            )
            _current_model = default_model
            _model_tested = True
            print(f"✅ Using model: {default_model}")
        except Exception as e:
            # If default fails, use fallback
            if "not_found_error" in str(e):
                fallback_model = ClaudeConfig.get_fallback_model()
                print(f"⚠️ Model {default_model} not available")
                print(f"   Falling back to: {fallback_model}")
                _current_model = fallback_model
                _model_tested = True
            else:
                # Re-raise if it's not a model availability error
                raise
    
    return _current_model if _current_model else ClaudeConfig.get_fallback_model()


async def chat_with_claude(
    messages: list,
    tools: list,
    max_tokens: int = None,
    model: str = None
) -> Message:
    """
    Send a chat message to Claude with tools.
    
    Args:
        messages: List of message dictionaries
        tools: List of available tools
        max_tokens: Maximum tokens for response (uses config default if None)
        model: Claude model to use (uses auto-detected if None)
        
    Returns:
        Message response from Claude
        
    Note:
        Model selection is automatic:
        - First tries Sonnet (better for complex automation)
        - Falls back to Haiku if Sonnet not available
        - Can be overridden with CLAUDE_MODEL env var (sonnet/haiku/opus)
    """
    from config import MCPConfig
    from core.system_prompts import get_system_prompt
    
    client = get_client()
    
    # Use provided values or get from config
    if model is None:
        model = get_model()
    if max_tokens is None:
        max_tokens = MCPConfig.get_max_tokens()
    
    # Get e-commerce system prompt
    system_message = get_system_prompt("ecommerce")
    
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system_message,
        messages=messages,
        tools=tools if tools else None,
    )
    
    return response


def format_message_for_display(message: Message) -> str:
    """
    Format a Claude message for console display.
    
    Args:
        message: Message from Claude
        
    Returns:
        Formatted string
    """
    output = []
    
    for block in message.content:
        if block.type == "text":
            output.append(block.text)
        elif block.type == "tool_use":
            output.append(f"\n[Using tool: {block.name}]")
            
    return "\n".join(output)

"""
Configuration settings for Android MCP.
Centralizes all configuration to maintain clean architecture.
"""

import os
from typing import Optional
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# ===== ANDROID CONFIGURATION =====

class AndroidConfig:
    """Configuration for Android device and app settings."""
    
    @staticmethod
    def get_ecommerce_package() -> str:
        """
        Get the package name for the e-commerce app to automate.
        Set via ECOMMERCE_PACKAGE or ECOMMERCE_PACKAGE_NAME env var.
        
        Examples:
        - com.inditex.zara.beta (Zara)
        - com.amazon.mShop.android.shopping (Amazon)
        - com.shopify.mobile (Shopify)
        - Any other e-commerce app package
        
        Returns:
            Package name string (default: empty, must be configured)
        """
        # Support both variable names for compatibility
        package = os.getenv("ECOMMERCE_PACKAGE") or os.getenv("ECOMMERCE_PACKAGE_NAME", "")
        if not package:
            raise ValueError(
                "No e-commerce app configured. Set ECOMMERCE_PACKAGE_NAME in .env file.\n"
                "Example: ECOMMERCE_PACKAGE_NAME=com.inditex.zara.beta"
            )
        return package

# ===== ANTHROPIC CONFIGURATION =====

class ClaudeConfig:
    """Configuration for Claude AI models."""
    
    # Available models (in order of capability)
    MODELS = {
        "opus": "claude-3-opus-20240229",      # Most capable, slowest, most expensive
        "sonnet": "claude-3-5-sonnet-20241022", # Balanced, good for tools
        "sonnet-45": "bedrock/claude-sonnet-4.5", # Corporate LiteLLM - Sonnet 4.5
        "sonnet-4": "bedrock/claude-sonnet-4",    # Corporate LiteLLM - Sonnet 4
        "haiku": "claude-3-haiku-20240307",     # Fastest, cheapest, limited tools
    }
    
    @staticmethod
    def use_corporate_proxy() -> bool:
        """
        Check if we should use corporate LiteLLM proxy instead of direct Anthropic API.
        
        Returns:
            True if corporate proxy variables are set, False otherwise
        """
        return bool(os.getenv("ANTHROPIC_AUTH_TOKEN") and os.getenv("ANTHROPIC_BASE_URL"))
    
    @staticmethod
    def get_default_model() -> str:
        """
        Get the default model to use.
        Can be overridden with CLAUDE_MODEL env var.
        
        Returns:
            Model identifier string
        """
        # Check environment override
        env_model = os.getenv("CLAUDE_MODEL", "").lower()
        if env_model in ClaudeConfig.MODELS:
            return ClaudeConfig.MODELS[env_model]
        
        # If using corporate proxy, default to Sonnet 4.5
        if ClaudeConfig.use_corporate_proxy():
            return ClaudeConfig.MODELS["sonnet-45"]
        
        # Otherwise: Try Sonnet first (better for tools), fallback to Haiku
        # This will be tested at runtime
        return ClaudeConfig.MODELS["sonnet"]
    
    @staticmethod
    def get_fallback_model() -> str:
        """Get fallback model if default fails."""
        # Corporate proxy fallback: try Sonnet 4 before Haiku
        if ClaudeConfig.use_corporate_proxy():
            return ClaudeConfig.MODELS["sonnet-4"]
        return ClaudeConfig.MODELS["haiku"]
    
    @staticmethod
    def get_api_key() -> Optional[str]:
        """
        Get API key/token from environment.
        Supports both direct Anthropic API and corporate LiteLLM proxy.
        
        Returns:
            API key or auth token
        """
        # Corporate proxy uses AUTH_TOKEN
        if ClaudeConfig.use_corporate_proxy():
            return os.getenv("ANTHROPIC_AUTH_TOKEN")
        
        # Direct API uses API_KEY
        return os.getenv("ANTHROPIC_API_KEY")
    
    @staticmethod
    def get_base_url() -> Optional[str]:
        """
        Get base URL for API endpoint.
        Only used when connecting to corporate LiteLLM proxy.
        
        Returns:
            Base URL or None for direct Anthropic API
        """
        return os.getenv("ANTHROPIC_BASE_URL")


# ===== GEMINI CONFIGURATION =====

class GeminiConfig:
    """Configuration for Google Gemini models."""
    
    # Available models (using correct model names from API)
    MODELS = {
        "flash-2.5": "gemini-2.5-flash",             # Newest stable 2.5 (1500 req/day)
        "flash-2": "gemini-2.0-flash-exp",           # 2.0 experimental (1500 req/day)
        "flash-stable": "gemini-flash-latest",       # Latest stable Flash
        "pro-latest": "gemini-pro-latest",           # Latest Pro (50 req/day)
        "flash-lite": "gemini-flash-lite-latest",    # Lite version (fast, limited)
    }
    
    @staticmethod
    def get_api_key() -> Optional[str]:
        """Get Google API key from environment."""
        return os.getenv("GOOGLE_API_KEY")
    
    @staticmethod
    def get_model() -> str:
        """
        Get Gemini model to use.
        Can be overridden with GEMINI_MODEL env var.
        """
        env_model = os.getenv("GEMINI_MODEL", "").lower()
        if env_model in GeminiConfig.MODELS:
            return GeminiConfig.MODELS[env_model]
        
        # Default to Gemini 2.5 Flash (newest stable, free, fast)
        return GeminiConfig.MODELS["flash-2.5"]
    
    @staticmethod
    def get_fallback_model() -> str:
        """Get fallback model if default fails."""
        # Try stable Flash alias, then Flash Lite
        return GeminiConfig.MODELS["flash-stable"]


# ===== AI PROVIDER SELECTION =====

class AIConfig:
    """Automatic AI provider selection based on available API keys."""
    
    @staticmethod
    def get_provider() -> str:
        """
        Detect which AI provider to use based on environment variables.
        Priority: Gemini (free) > Claude (paid/corporate)
        
        Returns:
            "gemini" or "claude"
        """
        # Check for explicit override
        override = os.getenv("AI_PROVIDER", "").lower()
        if override in ["gemini", "claude"]:
            return override
        
        # Auto-detect based on API keys
        has_gemini = bool(GeminiConfig.get_api_key())
        has_claude = bool(ClaudeConfig.get_api_key())
        
        if has_gemini and has_claude:
            # Both available - prefer Gemini (free)
            print("📍 Both Gemini and Claude available, using Gemini (free)")
            return "gemini"
        elif has_gemini:
            return "gemini"
        elif has_claude:
            return "claude"
        else:
            raise ValueError(
                "No AI API key found. Please set either:\n"
                "  - GOOGLE_API_KEY (for Gemini - free)\n"
                "  - ANTHROPIC_API_KEY (for Claude - paid)\n"
                "in your .env file"
            )


# ===== MCP CONFIGURATION =====

class MCPConfig:
    """Configuration for MCP server."""
    
    @staticmethod
    def get_log_level() -> str:
        """Get logging level."""
        return os.getenv("MCP_LOG_LEVEL", "ERROR")
    
    @staticmethod
    def get_max_tokens() -> int:
        """Get max tokens for Claude responses."""
        return int(os.getenv("CLAUDE_MAX_TOKENS", "4096"))

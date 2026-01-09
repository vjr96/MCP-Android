import os
import asyncio
from dotenv import load_dotenv
from core.cli import main

# Load environment variables
load_dotenv()

# Verify at least one API key is set
has_gemini = bool(os.getenv("GOOGLE_API_KEY"))
has_claude = bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))

if not has_gemini and not has_claude:
    print("❌ Error: No AI API key found")
    print("\nPlease set one of the following in your .env file:")
    print("  - GOOGLE_API_KEY (Gemini - free)")
    print("  - ANTHROPIC_API_KEY (Claude - paid)")
    exit(1)

if __name__ == "__main__":
    asyncio.run(main())

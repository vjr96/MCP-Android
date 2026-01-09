import sys
import asyncio
from prompt_toolkit import PromptSession
from prompt_toolkit.styles import Style
from core.chat import ChatSession
from mcp_client import MCPClient


class CLI:
    """Command-line interface for Android MCP Chat."""
    
    def __init__(self):
        self.session: PromptSession = None
        self.chat_session: ChatSession = None
        self.clients: dict[str, MCPClient] = {}
        
        # Define prompt style
        self.style = Style.from_dict({
            'prompt': '#00aa00 bold',
        })
        
    async def setup(self):
        """Setup the CLI and connect to MCP servers."""
        print("🤖 Android Ecommerce MCP Chat")
        print("=" * 50)
        
        # Initialize prompt session
        self.session = PromptSession(style=self.style)
        
        # Connect to Android MCP server
        print("Connecting to Android MCP server...")
        
        # Get absolute path to server
        import os
        import sys
        server_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "android_mcp_server.py"
        )
        
        android_client = MCPClient(
            command=sys.executable,  # Use current Python interpreter
            args=[server_path],
            env=None
        )
        await android_client.connect()
        self.clients["android"] = android_client
        print("✓ Connected to Android MCP server")
        
        # Initialize chat session
        self.chat_session = ChatSession(self.clients)
        await self.chat_session.initialize()
        
        print(f"✓ Loaded {len(self.chat_session.tools)} tools")
        print("\nType your message or use commands:")
        print("  /help           - Show help")
        print("  /clear          - Clear chat history")
        print("  /tools          - List available tools")
        print("  /prompts        - List available prompts")
        print("  /use <prompt> [args] - Use a prompt (e.g., /use name key=val)")
        print("  /exit           - Exit the application")
        print("=" * 50)
        
    async def run(self):
        """Run the main CLI loop."""
        await self.setup()
        
        while True:
            try:
                # Get user input
                user_input = await self.session.prompt_async(
                    [('class:prompt', '\n> ')],
                    multiline=False
                )
                
                if not user_input.strip():
                    continue
                
                # Handle commands
                if user_input.startswith("/"):
                    await self.handle_command(user_input)
                    continue
                
                # Send message to Claude
                print("\n🤔 Thinking...")
                response = await self.chat_session.send_message(user_input)
                print(f"\n💬 {response}")
                
            except KeyboardInterrupt:
                print("\n\nUse /exit to quit")
                continue
            except EOFError:
                break
            except Exception as e:
                print(f"\n❌ Error: {e}")
                
        await self.cleanup()
        
    async def handle_command(self, command: str):
        """Handle CLI commands."""
        cmd = command.lower().strip()
        
        if cmd == "/exit" or cmd == "/quit":
            print("Goodbye! 👋")
            await self.cleanup()
            sys.exit(0)
            
        elif cmd == "/help":
            print("\nAvailable commands:")
            print("  /help           - Show this help message")
            print("  /clear          - Clear chat history")
            print("  /tools          - List available tools")
            print("  /prompts        - List available prompts")
            print("  /use <prompt> [args] - Use a predefined prompt")
            print("                   Format: /use <name> key1=value1 key2=\"value2\"")
            print("                   Example: /use search_product product=VESTIDO")
            print("  /exit           - Exit the application")
            
        elif cmd == "/clear":
            self.chat_session.clear_history()
            print("✓ Chat history cleared")
            
        elif cmd == "/tools":
            print(f"\nAvailable tools ({len(self.chat_session.tools)}):")
            for tool in self.chat_session.tools:
                print(f"  • {tool['name']}: {tool['description']}")
        
        elif cmd == "/prompts":
            print("\nAvailable prompts:")
            for client_name, client in self.clients.items():
                try:
                    prompts = await client.list_prompts()
                    if prompts:
                        print(f"\n  From {client_name}:")
                        for prompt in prompts:
                            print(f"    • /{prompt.name}: {prompt.description}")
                except:
                    pass
        
        elif cmd.startswith("/use "):
            # Extract prompt name and arguments
            parts = command[5:].strip().split(maxsplit=1)
            prompt_name = parts[0]
            args_str = parts[1] if len(parts) > 1 else ""
            
            # Parse arguments in format: key1=value1 key2=value2
            args_dict = {}
            if args_str:
                import re
                # Match key="value" or key=value patterns
                pattern = r'(\w+)=(?:"([^"]*)"|(\S+))'
                matches = re.findall(pattern, args_str)
                for key, quoted_val, unquoted_val in matches:
                    args_dict[key] = quoted_val if quoted_val else unquoted_val
            
            # Get the prompt
            for client in self.clients.values():
                try:
                    prompts = await client.list_prompts()
                    matching = [p for p in prompts if p.name == prompt_name]
                    if matching:
                        # Get prompt with parsed arguments
                        result = await client.get_prompt(prompt_name, args_dict)
                        
                        print(f"\n🎯 Using prompt: {prompt_name}")
                        if args_dict:
                            print(f"📝 Arguments: {args_dict}")
                        
                        # Send the prompt messages as user input
                        for msg in result.messages:
                            # Handle both dict and object message formats
                            if isinstance(msg, dict):
                                content = msg.get('content', {})
                                if isinstance(content, dict):
                                    text = content.get('text', '')
                                else:
                                    text = str(content)
                            elif hasattr(msg, 'content'):
                                if hasattr(msg.content, 'text'):
                                    text = msg.content.text
                                else:
                                    text = str(msg.content)
                            else:
                                continue
                            
                            if text:
                                response = await self.chat_session.send_message(text)
                                print(f"\n💬 {response}")
                        return
                except Exception as e:
                    print(f"❌ Error using prompt: {e}")
                    import traceback
                    traceback.print_exc()
                    continue
            
            print(f"❌ Prompt '{prompt_name}' not found. Use /prompts to see available prompts.")
                
        else:
            print(f"Unknown command: {command}")
            print("Type /help for available commands")
            
    async def cleanup(self):
        """Cleanup resources."""
        # Close session and generate report
        self.chat_session.close_session()
        
        # Close MCP clients
        for client in self.clients.values():
            await client.close()


async def main():
    """Main entry point."""
    cli = CLI()
    await cli.run()


if __name__ == "__main__":
    asyncio.run(main())

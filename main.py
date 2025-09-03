#!/usr/bin/env python3
import asyncio
import signal
import sys
from proxy.server import MCPProxyServer

async def main():
    """Main entry point for Box MCP Proxy"""
    proxy = MCPProxyServer()
    
    # Handle graceful shutdown
    def signal_handler(signum, frame):
        asyncio.create_task(proxy.shutdown())
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    try:
        await proxy.start()
    except KeyboardInterrupt:
        pass
    except (ValueError, ConnectionError, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        await proxy.shutdown()

if __name__ == "__main__":
    asyncio.run(main())
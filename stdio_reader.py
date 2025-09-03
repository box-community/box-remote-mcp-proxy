import asyncio
import sys
from typing import AsyncGenerator

class AsyncSTDIOReader:
    def __init__(self):
        self.loop = None
    
    async def read_messages(self) -> AsyncGenerator[str, None]:
        """Read JSON-RPC messages from stdin"""
        self.loop = asyncio.get_event_loop()
        
        while True:
            try:
                line = await self._read_line()
                if not line:
                    break
                yield line.strip()
            except asyncio.CancelledError:
                break
            except (OSError, EOFError):
                break
    
    async def _read_line(self) -> str:
        """Read a single line from stdin"""
        # Use asyncio's run_in_executor for blocking stdin reads
        line = await self.loop.run_in_executor(None, sys.stdin.readline)
        return line
import logging
import sys
from typing import Optional

def setup_logger(name: str = "box-mcp-proxy", level: str = "ERROR") -> logging.Logger:
    """Set up logger for the proxy server"""
    logger = logging.getLogger(name)
    
    if logger.handlers:
        return logger
    
    # Set level
    log_level = getattr(logging, level.upper(), logging.INFO)
    logger.setLevel(log_level)
    
    # Create handler that writes to stderr (so it doesn't interfere with STDIO MCP)
    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(log_level)
    
    # Create formatter
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    handler.setFormatter(formatter)
    
    logger.addHandler(handler)
    return logger
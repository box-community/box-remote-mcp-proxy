from typing import Optional, Dict, Any
from logger import setup_logger

class MemoryTokenStorage:
    """In-memory only token storage - most secure but requires re-auth on restart"""
    
    def __init__(self):
        self.tokens: Optional[Dict[str, Any]] = None
        self.logger = setup_logger("memory_storage")
        self.logger.info("Using in-memory token storage (no persistence)")
    
    def save_tokens(self, tokens: Dict[str, Any]) -> bool:
        """Save tokens to memory only"""
        self.tokens = tokens.copy()
        self.logger.info("Tokens saved to memory")
        return True
    
    def load_tokens(self) -> Optional[Dict[str, Any]]:
        """Load tokens from memory"""
        if self.tokens:
            self.logger.info("Tokens loaded from memory")
            return self.tokens.copy()
        return None
    
    def delete_tokens(self) -> bool:
        """Delete tokens from memory"""
        self.tokens = None
        self.logger.info("Tokens deleted from memory")
        return True
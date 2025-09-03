import os
import sys
import tempfile
from typing import Optional
from dotenv import load_dotenv

# Load .env file if it exists, but don't fail if it doesn't
try:
    load_dotenv()
except:
    pass

class Config:
    BOX_CLIENT_ID = os.getenv("BOX_CLIENT_ID")
    BOX_REDIRECT_PORT = int(os.getenv("BOX_REDIRECT_PORT", "8080"))
    BOX_MCP_SERVER_URL = os.getenv("BOX_MCP_SERVER_URL", "https://mcp.box.com")
    TOKEN_FILE = os.getenv("TOKEN_FILE", os.path.join(tempfile.gettempdir(), "box_tokens.json"))
    
    # Security options: "keyring", "memory", "encrypted", "plaintext"
    TOKEN_STORAGE_TYPE = os.getenv("TOKEN_STORAGE_TYPE", "keyring")
    
    @staticmethod
    def get_client_secret() -> str:
        """Get client secret from keychain or fallback to env var"""
        try:
            import keyring
            secret = keyring.get_password("box-mcp-proxy", "client-secret")
            if secret:
                return secret
        except ImportError:
            pass
        except Exception:
            pass
        
        # Fallback to environment variable
        return os.getenv("BOX_CLIENT_SECRET", "")
    
    @classmethod
    def get_client_secret_safe(cls) -> Optional[str]:
        """Get client secret without raising exceptions"""
        try:
            return cls.get_client_secret()
        except Exception:
            return None
    
    @classmethod
    def validate(cls):
        missing = []
        if not cls.BOX_CLIENT_ID:
            missing.append("BOX_CLIENT_ID")
        if not cls.get_client_secret():
            missing.append("BOX_CLIENT_SECRET")
        if missing:
            raise ValueError(f"Missing required credentials: {missing}")
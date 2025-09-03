import keyring
import json
from typing import Optional, Dict, Any
from logger import setup_logger

class SecureTokenStorage:
    """Secure token storage using OS keychain/keyring"""
    
    def __init__(self, service_name: str = "box-mcp-proxy"):
        self.service_name = service_name
        self.username = "box_oauth_tokens"
        self.logger = setup_logger("secure_storage")
    
    def save_tokens(self, tokens: Dict[str, Any]) -> bool:
        """Save tokens to secure storage"""
        try:
            token_json = json.dumps(tokens)
            keyring.set_password(self.service_name, self.username, token_json)
            self.logger.info("Tokens saved to secure storage")
            return True
        except (ValueError, keyring.errors.KeyringError) as e:
            self.logger.error(f"Failed to save tokens to secure storage: {e}")
            return False
    
    def load_tokens(self) -> Optional[Dict[str, Any]]:
        """Load tokens from secure storage"""
        try:
            token_json = keyring.get_password(self.service_name, self.username)
            if token_json:
                tokens = json.loads(token_json)
                self.logger.info("Tokens loaded from secure storage")
                return tokens
            return None
        except (ValueError, keyring.errors.KeyringError) as e:
            self.logger.error(f"Failed to load tokens from secure storage: {e}")
            return None
    
    def delete_tokens(self) -> bool:
        """Delete tokens from secure storage"""
        try:
            keyring.delete_password(self.service_name, self.username)
            self.logger.info("Tokens deleted from secure storage")
            return True
        except keyring.errors.KeyringError as e:
            self.logger.error(f"Failed to delete tokens from secure storage: {e}")
            return False
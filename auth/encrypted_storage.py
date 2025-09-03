import json
import os
import base64
import secrets
from typing import Optional, Dict, Any
from cryptography.fernet import Fernet
from logger import setup_logger

class EncryptedTokenStorage:
    """Encrypted token storage using random encryption key stored in keychain"""
    
    def __init__(self, token_file: str):
        self.token_file = token_file
        self.key_file = f"{token_file}.key"
        self.logger = setup_logger("encrypted_storage")
        self._key = self._get_or_create_encryption_key()
        self._cipher = Fernet(self._key)
    
    def _get_or_create_encryption_key(self) -> bytes:
        """Get existing or create new random encryption key"""
        try:
            import keyring
            service_name = "box-mcp-proxy"
            key_username = "encryption-key"
            
            # Try to get existing key from keychain
            stored_key = keyring.get_password(service_name, key_username)
            if stored_key:
                return base64.urlsafe_b64decode(stored_key.encode())
            
            # Generate new random key and store in keychain
            key = Fernet.generate_key()
            key_b64 = base64.urlsafe_b64encode(key).decode()
            keyring.set_password(service_name, key_username, key_b64)
            self.logger.info("Generated new encryption key and stored in keychain")
            return key
            
        except ImportError:
            # Fallback: store key in separate file with warning
            self.logger.warning("Keyring not available, storing encryption key in file (less secure)")
            return self._file_based_key()
    
    def _file_based_key(self) -> bytes:
        """Fallback: store encryption key in separate file"""
        if os.path.exists(self.key_file):
            with open(self.key_file, 'rb') as f:
                return base64.urlsafe_b64decode(f.read())
        
        # Generate new key
        key = Fernet.generate_key()
        with open(self.key_file, 'wb') as f:
            f.write(base64.urlsafe_b64encode(key))
        
        # Set restrictive permissions
        os.chmod(self.key_file, 0o600)
        self.logger.warning(f"Encryption key stored in file: {self.key_file}")
        return key
    
    def save_tokens(self, tokens: Dict[str, Any]) -> bool:
        """Save encrypted tokens to file"""
        try:
            token_json = json.dumps(tokens)
            encrypted_data = self._cipher.encrypt(token_json.encode())
            
            with open(self.token_file, 'wb') as f:
                f.write(encrypted_data)
            
            # Set restrictive permissions
            os.chmod(self.token_file, 0o600)
            self.logger.info(f"Encrypted tokens saved to {self.token_file}")
            return True
        except (OSError, IOError, PermissionError) as e:
            self.logger.error(f"Failed to save encrypted tokens: {e}")
            return False
    
    def load_tokens(self) -> Optional[Dict[str, Any]]:
        """Load and decrypt tokens from file"""
        try:
            if not os.path.exists(self.token_file):
                return None
                
            with open(self.token_file, 'rb') as f:
                encrypted_data = f.read()
            
            decrypted_data = self._cipher.decrypt(encrypted_data)
            tokens = json.loads(decrypted_data.decode())
            self.logger.info(f"Encrypted tokens loaded from {self.token_file}")
            return tokens
        except (OSError, IOError, ValueError) as e:
            self.logger.error(f"Failed to load encrypted tokens: {e}")
            return None
    
    def delete_tokens(self) -> bool:
        """Delete encrypted token file"""
        try:
            if os.path.exists(self.token_file):
                os.remove(self.token_file)
                self.logger.info(f"Encrypted token file deleted: {self.token_file}")
            return True
        except (OSError, IOError, PermissionError) as e:
            self.logger.error(f"Failed to delete encrypted tokens: {e}")
            return False
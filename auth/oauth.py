import json
import secrets
import base64
import hashlib
import urllib.parse
import webbrowser
import asyncio
import os
import tempfile
from typing import Optional, Dict, Any
import httpx
from fastapi import FastAPI, Request
import uvicorn
import threading
import time
from config import Config
from logger import setup_logger

class BoxOAuthManager:
    def __init__(self):
        self.logger = setup_logger("oauth")
        self.client_id = Config.BOX_CLIENT_ID
        self.client_secret = Config.get_client_secret()
        self.redirect_port = Config.BOX_REDIRECT_PORT
        self.redirect_uri = f"http://localhost:{self.redirect_port}/callback"
        
        # Validate we have required credentials
        if not self.client_id:
            raise ValueError("Missing BOX_CLIENT_ID")
        if not self.client_secret:
            raise ValueError("Missing BOX_CLIENT_SECRET")
        
        # Initialize secure storage based on configuration
        storage_type = Config.TOKEN_STORAGE_TYPE
        if storage_type == "keyring":
            try:
                from .secure_storage import SecureTokenStorage
                self.storage = SecureTokenStorage()
                self.logger.info("Using keyring storage for tokens")
            except ImportError:
                self.logger.warning("Keyring not available, falling back to plaintext storage")
                storage_type = "plaintext"
        
        if storage_type == "memory":
            from .memory_storage import MemoryTokenStorage
            self.storage = MemoryTokenStorage()
        elif storage_type == "encrypted":
            try:
                from .encrypted_storage import EncryptedTokenStorage
                self.storage = EncryptedTokenStorage(Config.TOKEN_FILE)
                self.logger.info("Using encrypted file storage for tokens")
            except ImportError:
                self.logger.warning("Cryptography not available, falling back to plaintext storage")
                storage_type = "plaintext"
        
        if storage_type == "plaintext":
            # Keep existing file-based storage as fallback
            self.storage = None
            self.token_file = Config.TOKEN_FILE
            self.logger.warning(f"Using plaintext storage for tokens: {self.token_file}")
            
        self.authorization_code = None
        self.auth_server = None
        self.tokens = self._load_tokens()
        
    def _generate_pkce_pair(self):
        """Generate PKCE code verifier and challenge"""
        code_verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode('utf-8').rstrip('=')
        code_challenge = base64.urlsafe_b64encode(
            hashlib.sha256(code_verifier.encode('utf-8')).digest()
        ).decode('utf-8').rstrip('=')
        return code_verifier, code_challenge
    
    def _load_tokens(self) -> Optional[Dict[str, Any]]:
        """Load tokens using configured storage method"""
        if self.storage:
            return self.storage.load_tokens()
        else:
            # Fallback to file storage
            try:
                with open(self.token_file, 'r') as f:
                    return json.load(f)
            except (FileNotFoundError, json.JSONDecodeError):
                return None
    
    def _save_tokens(self, tokens: Dict[str, Any]):
        """Save tokens using configured storage method"""
        if self.storage:
            success = self.storage.save_tokens(tokens)
            if success:
                self.tokens = tokens
            else:
                raise RuntimeError("Failed to save tokens to secure storage")
        else:
            # Fallback to file storage
            try:
                with open(self.token_file, 'w') as f:
                    json.dump(tokens, f)
                os.chmod(self.token_file, 0o600)  # Restrict permissions
                self.tokens = tokens
                self.logger.info(f"Tokens saved to {self.token_file}")
            except (OSError, IOError, PermissionError) as e:
                self.logger.error(f"Failed to save tokens to {self.token_file}: {e}")
                raise
    
    def _is_token_valid(self) -> bool:
        """Check if current access token is valid"""
        if not self.tokens or 'access_token' not in self.tokens:
            return False
        
        # Check expiration (tokens expire in 1 hour)
        expires_at = self.tokens.get('expires_at', 0)
        return time.time() < expires_at - 60  # 60 second buffer
    
    async def get_valid_token(self) -> Optional[str]:
        """Get a valid access token, refreshing if necessary"""
        if self._is_token_valid():
            return self.tokens['access_token']
        
        if self.tokens and 'refresh_token' in self.tokens:
            if await self._refresh_token():
                return self.tokens['access_token']
        
        # Need to start OAuth flow
        return await self._start_oauth_flow()
    
    async def _refresh_token(self) -> bool:
        """Refresh the access token using refresh token"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://api.box.com/oauth2/token",
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": self.tokens['refresh_token'],
                        "client_id": self.client_id,
                        "client_secret": self.client_secret
                    }
                )
                response.raise_for_status()
            
            token_data = response.json()
            token_data['expires_at'] = time.time() + token_data['expires_in']
            self._save_tokens(token_data)
            return True
        except (httpx.RequestError, httpx.HTTPStatusError, ValueError, KeyError) as e:
            self.logger.error(f"Token refresh failed: {e}")
            return False
    
    async def _start_oauth_flow(self) -> Optional[str]:
        """Start OAuth authorization code flow"""
        code_verifier, code_challenge = self._generate_pkce_pair()
        state = secrets.token_urlsafe(32)
        
        # Start local server for callback
        self._start_callback_server()
        
        # Build authorization URL
        auth_params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": "root_readwrite ai.readwrite",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256"
        }
        
        auth_url = f"https://account.box.com/api/oauth2/authorize?{urllib.parse.urlencode(auth_params)}"
        
        self.logger.info("Starting Box OAuth flow")
        self.logger.info(f"Opening browser for Box authentication")
        self.logger.info(f"If browser doesn't open, visit: {auth_url}")
        webbrowser.open(auth_url)
        
        # Wait for callback
        await self._wait_for_callback()
        
        if self.authorization_code:
            return await self._exchange_code_for_token(self.authorization_code, code_verifier)
        
        return None
    
    def _start_callback_server(self):
        """Start FastAPI server for OAuth callback"""
        app = FastAPI()
        
        @app.get("/callback")
        async def oauth_callback(request: Request):
            code = request.query_params.get("code")
            state = request.query_params.get("state")
            
            if code:
                self.authorization_code = code
                return {"message": "Authorization successful! You can close this window."}
            else:
                error = request.query_params.get("error", "Unknown error")
                return {"error": f"Authorization failed: {error}"}
        
        # Start server in separate thread
        def run_server():
            uvicorn.run(app, host="localhost", port=self.redirect_port, log_level="error")
        
        self.auth_server_thread = threading.Thread(target=run_server, daemon=True)
        self.auth_server_thread.start()
        time.sleep(1)  # Give server time to start
    
    async def _wait_for_callback(self, timeout=300):
        """Wait for OAuth callback"""
        start_time = time.time()
        while not self.authorization_code and (time.time() - start_time) < timeout:
            await asyncio.sleep(1)
        
        if not self.authorization_code:
            raise TimeoutError("OAuth authorization timed out")
    
    async def _exchange_code_for_token(self, code: str, code_verifier: str) -> Optional[str]:
        """Exchange authorization code for access token"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://api.box.com/oauth2/token",
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "client_id": self.client_id,
                        "client_secret": self.client_secret,
                        "redirect_uri": self.redirect_uri,
                        "code_verifier": code_verifier
                    }
                )
                response.raise_for_status()
            
            token_data = response.json()
            token_data['expires_at'] = time.time() + token_data['expires_in']
            self._save_tokens(token_data)
            return token_data['access_token']
        except (httpx.RequestError, httpx.HTTPStatusError, ValueError, KeyError) as e:
            self.logger.error(f"Token exchange failed: {e}")
            return None
import json
import httpx
from typing import Dict, Any, AsyncGenerator, Optional
from logger import setup_logger

class StreamableHTTPClient:
    def __init__(self, base_url: str, auth_token: str):
        self.logger = setup_logger("http_client")
        self.base_url = base_url
        self.auth_token = auth_token
        self.client = httpx.AsyncClient(timeout=30.0)
    
    async def send_message(self, message: Dict[str, Any]) -> AsyncGenerator[Dict[str, Any], None]:
        """Send MCP message to remote server and yield responses"""
        
        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream"
        }
        
        try:
            async with self.client.stream(
                "POST",
                self.base_url,
                json=message,
                headers=headers
            ) as response:
                response.raise_for_status()
                
                content_type = response.headers.get("content-type", "")
                
                # Handle HTTP 202 with empty body (common for notifications)
                if response.status_code == 202:
                    response_text = await response.aread()
                    if not response_text.strip():
                        # Don't yield anything for successful notifications with no response
                        return
                
                if "text/event-stream" in content_type:
                    # Handle SSE stream
                    async for line in response.aiter_lines():
                        if line.startswith("data: "):
                            data = line[6:]  # Remove "data: " prefix
                            if data.strip() and data.strip() != "[DONE]":
                                try:
                                    parsed_data = json.loads(data)
                                    yield parsed_data
                                except json.JSONDecodeError as e:
                                    self.logger.error(f"Failed to parse SSE JSON: {data} - Error: {e}")
                                    continue
                elif "application/json" in content_type:
                    # Handle single JSON response
                    data = await response.aread()
                    yield json.loads(data)
                else:
                    # Log more details about the unexpected content type
                    response_text = await response.aread()
                    self.logger.error(f"Unexpected content type '{content_type}' for {self.base_url}")
                    self.logger.error(f"Response status: {response.status_code}")
                    self.logger.error(f"Response headers: {dict(response.headers)}")
                    self.logger.error(f"Response body (first 1000 chars): {response_text[:1000]}")
                    raise ValueError(f"Unexpected content type: {content_type}")
                    
        except httpx.HTTPStatusError as e:
            self.logger.error(f"HTTP error {e.response.status_code}: {e.response.text}")
            error_response = {
                "jsonrpc": "2.0",
                "error": {
                    "code": e.response.status_code,
                    "message": f"HTTP {e.response.status_code}: {e.response.text}"
                }
            }
            if "id" in message:
                error_response["id"] = message["id"]
            yield error_response
        except (httpx.RequestError, httpx.HTTPStatusError, ValueError) as e:
            self.logger.error(f"Transport error: {str(e)}")
            error_response = {
                "jsonrpc": "2.0",
                "error": {
                    "code": -32000,
                    "message": f"Transport error: {str(e)}"
                }
            }
            if "id" in message:
                error_response["id"] = message["id"]
            yield error_response
    
    async def close(self):
        """Close the HTTP client"""
        await self.client.aclose()
    
    def update_auth_token(self, new_token: str):
        """Update the authentication token"""
        self.auth_token = new_token
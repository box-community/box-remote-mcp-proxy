import json
import sys
import asyncio
from typing import Dict, Any, Optional
from auth.oauth import BoxOAuthManager
from transport.http_client import StreamableHTTPClient
from config import Config
from logger import setup_logger
from stdio_reader import AsyncSTDIOReader

class MCPProxyServer:
    def __init__(self):
        self.logger = setup_logger("proxy")
        self.oauth_manager = BoxOAuthManager()
        self.http_client: Optional[StreamableHTTPClient] = None
        self.stdio_reader = AsyncSTDIOReader()
        self.session_id = None
    
    async def start(self):
        """Start the MCP proxy server"""
        Config.validate()
        
        # Get valid token
        self.logger.info("Starting Box MCP Proxy Server")
        token = await self.oauth_manager.get_valid_token()
        if not token:
            raise RuntimeError("Failed to obtain valid Box token")
        
        # Initialize HTTP client
        self.http_client = StreamableHTTPClient(Config.BOX_MCP_SERVER_URL, token)
        
        # Start STDIO message loop
        await self._stdio_loop()
    
    async def _stdio_loop(self):
        """Main STDIO message processing loop"""
        try:
            async for line in self.stdio_reader.read_messages():
                if not line:
                    break
                
                # Parse JSON-RPC message
                try:
                    message = json.loads(line)
                except json.JSONDecodeError as e:
                    await self._send_error_response(None, -32700, f"Parse error: {e}")
                    continue
                
                # Process message
                await self._process_message(message)
                
        except KeyboardInterrupt:
            self.logger.info("Received interrupt signal")
        except (ConnectionError, OSError) as e:
            self.logger.error(f"STDIO loop error: {e}")
            await self._send_error_response(None, -32000, f"Internal error: {e}")
    
    async def _process_message(self, message: Dict[str, Any]):
        """Process incoming MCP message"""
        method = message.get("method")
        
        # Handle unsupported methods gracefully
        if method in ["prompts/list", "resources/list"]:
            await self._handle_unsupported_method(message)
            return
        
        # Ensure we have a valid token before forwarding
        token = await self.oauth_manager.get_valid_token()
        if not token:
            await self._send_error_response(
                message.get("id"), 
                -32000, 
                "Authentication failed"
            )
            return
        
        # Update token in HTTP client if it changed
        if self.http_client.auth_token != token:
            self.http_client.update_auth_token(token)
        
        # Forward message to Box MCP server
        try:
            async for response in self.http_client.send_message(message):
                # Additional validation for responses from Box server
                if not isinstance(response, dict):
                    self.logger.error(f"Box server returned non-dict response: {type(response)} - {response}")
                    await self._send_error_response(
                        message.get("id"),
                        -32000,
                        "Invalid response from Box server"
                    )
                    continue
                    
                # Check for required JSON-RPC fields
                if "jsonrpc" not in response:
                    self.logger.error(f"Box server response missing jsonrpc field: {response}")
                    await self._send_error_response(
                        message.get("id"),
                        -32000,
                        "Invalid JSON-RPC response from Box server"
                    )
                    continue
                
                # Fix JSON Schema patterns that cause Zod validation errors
                if message.get("method") == "tools/list" and "result" in response and "tools" in response["result"]:
                    for tool in response["result"]["tools"]:
                        if "inputSchema" in tool:
                            schema = tool["inputSchema"]
                            self._fix_schema_for_zod(schema, tool["name"])
                
                await self._send_response(response)
        except (httpx.RequestError, httpx.HTTPStatusError, ValueError, KeyError) as e:
            self.logger.error(f"Proxy error: {str(e)}")
            await self._send_error_response(
                message.get("id"),
                -32000,
                f"Proxy error: {str(e)}"
            )
    
    async def _handle_unsupported_method(self, message: Dict[str, Any]):
        """Handle methods that Box MCP server doesn't support"""
        method = message.get("method")
        request_id = message.get("id")
        
        if request_id is None:
            # Notification, no response needed
            return
        
        # Return appropriate empty response
        if method == "prompts/list":
            response = {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"prompts": []}
            }
        elif method == "resources/list":
            response = {
                "jsonrpc": "2.0", 
                "id": request_id,
                "result": {"resources": []}
            }
        else:
            # Fallback for other unsupported methods
            await self._send_error_response(request_id, -32601, "Method not found")
            return
        
        await self._send_response(response)
    
    async def _send_response(self, response: Dict[str, Any]):
        """Send response back via STDIO"""
        try:
            # Validate response structure before sending
            if not self._is_valid_jsonrpc_response(response):
                self.logger.error(f"Invalid response structure: {response}")
                return
            
            # Ensure JSON is properly formatted and doesn't contain invalid characters
            try:
                # Use standard JSON formatting that Claude Code expects
                output = json.dumps(response, ensure_ascii=False, indent=None) + "\n"
            except TypeError as e:
                self.logger.error(f"JSON serialization error: {e} - Response: {response}")
                await self._send_error_response(
                    response.get("id"),
                    -32000,
                    "Failed to serialize response"
                )
                return
            
            # Validate the JSON can be parsed back
            try:
                json.loads(output.strip())
            except json.JSONDecodeError as e:
                self.logger.error(f"Generated invalid JSON: {e} - Output: {output[:1000]}...")
                await self._send_error_response(
                    response.get("id"),
                    -32000,
                    "Invalid JSON response generated"
                )
                return
            
            sys.stdout.write(output)
            sys.stdout.flush()
        except BrokenPipeError:
            self.logger.warning("Client disconnected (broken pipe)")
            raise
        except (OSError, IOError) as e:
            self.logger.error(f"Failed to send response: {e}")
            raise
    
    def _is_valid_jsonrpc_response(self, response: Dict[str, Any]) -> bool:
        """Validate JSON-RPC response structure"""
        if response.get("jsonrpc") != "2.0":
            return False
        
        # Must have either result or error, and may have id
        has_result = "result" in response
        has_error = "error" in response
        
        # Cannot have both result and error
        if has_result and has_error:
            return False
        
        # Must have either result or error
        if not has_result and not has_error:
            return False
        
        return True
    
    async def _send_error_response(self, request_id: Optional[Any], code: int, message: str):
        """Send JSON-RPC error response"""
        error_response = {
            "jsonrpc": "2.0",
            "error": {
                "code": code,
                "message": message
            }
        }
        # Always include id field for Claude Code's Zod validation, even if it's null
        error_response["id"] = request_id
        
        await self._send_response(error_response)
    
    def _fix_schema_for_zod(self, obj, tool_name, path=""):
        """Recursively fix JSON Schema patterns that cause Zod validation errors"""
        if isinstance(obj, dict):
            # Fix complex anyOf patterns with nested object schemas
            if ("anyOf" in obj and 
                any(isinstance(option, dict) and "properties" in option and 
                    any("anyOf" in str(prop) for prop in option.get("properties", {}).values())
                    for option in obj.get("anyOf", []))):
                
                # Replace with a simpler pattern that Zod can handle
                obj["anyOf"] = [{"type": "string"}, {"type": "number"}, {"type": "object"}]
            
            # Recursively process nested objects
            for key, value in obj.items():
                new_path = f"{path}.{key}" if path else key
                self._fix_schema_for_zod(value, tool_name, new_path)
                
        elif isinstance(obj, list):
            # Process list items
            for i, item in enumerate(obj):
                new_path = f"{path}[{i}]" if path else f"[{i}]"
                self._fix_schema_for_zod(item, tool_name, new_path)
    
    async def shutdown(self):
        """Clean shutdown"""
        if self.http_client:
            await self.http_client.close()
#!/usr/bin/env python3
"""
Box MCP Proxy Setup Script

This script helps new users securely configure their Box API credentials
and choose appropriate security settings for token storage.
"""

import os
import getpass
import sys
import re
import subprocess
import venv
from pathlib import Path

def validate_box_credentials(client_id: str, client_secret: str) -> bool:
    """Validate Box API credential formats"""
    # Box client IDs are typically 32-character alphanumeric strings
    client_id_pattern = r'^[a-zA-Z0-9]{32}$'
    
    # Box client secrets are typically 32-character alphanumeric strings
    client_secret_pattern = r'^[a-zA-Z0-9]{32}$'
    
    if not re.match(client_id_pattern, client_id):
        print("Error: Client ID should be a 32-character alphanumeric string")
        return False
    
    if not re.match(client_secret_pattern, client_secret):
        print("Error: Client Secret should be a 32-character alphanumeric string")
        return False
    
    return True

def setup_virtual_environment():
    """Create virtual environment and install dependencies if needed"""
    venv_path = Path(".venv")
    
    if venv_path.exists():
        print("✓ Virtual environment already exists")
        return True
    
    print("Creating virtual environment...")
    try:
        venv.create(venv_path, with_pip=True)
        print("✓ Virtual environment created")
        
        # Install requirements
        print("Installing dependencies...")
        pip_path = venv_path / ("Scripts" if os.name == "nt" else "bin") / "pip"
        result = subprocess.run([str(pip_path), "install", "-r", "requirements.txt"], 
                              capture_output=True, text=True)
        
        if result.returncode != 0:
            print(f"Error installing dependencies: {result.stderr}")
            return False
        
        print("✓ Dependencies installed")
        return True
        
    except Exception as e:
        print(f"Error setting up virtual environment: {e}")
        return False

def clear_existing_tokens():
    """Clear any existing tokens from all storage types"""
    print("Clearing existing tokens from secure storage...")
    
    # Clear keyring tokens
    try:
        import keyring
        service_name = "box-mcp-proxy"
        username = "box-tokens"
        
        try:
            keyring.delete_password(service_name, username)
            print("✓ Cleared tokens from keychain")
        except keyring.errors.PasswordDeleteError:
            pass
    except ImportError:
        pass
    
    # Clear encrypted file tokens and keys
    try:
        from config import Config
        token_file = Config.TOKEN_FILE
        key_file = f"{token_file}.key"
        
        if os.path.exists(token_file):
            os.remove(token_file)
            print("✓ Cleared encrypted token file")
        
        if os.path.exists(key_file):
            os.remove(key_file)
            print("✓ Cleared encryption key file")
        
        # Also clear encryption key and client secret from keychain if they exist
        try:
            import keyring
            try:
                keyring.delete_password("box-mcp-proxy", "encryption-key")
                print("✓ Cleared encryption key from keychain")
            except keyring.errors.PasswordDeleteError:
                pass
            
            try:
                keyring.delete_password("box-mcp-proxy", "client-secret")
                print("✓ Cleared client secret from keychain")
            except keyring.errors.PasswordDeleteError:
                pass
        except ImportError:
            pass
            
    except (OSError, IOError) as e:
        print(f"Warning: Could not clear token files: {e}")
    
    # Memory tokens clear automatically when process restarts
    # Plaintext tokens use same file as encrypted, so already cleared above

def create_env_file():
    """Create .env file with user-provided credentials"""
    print("=== Box MCP Proxy Setup ===\n")
    
    env_path = Path(".env")
    if env_path.exists():
        response = input(".env file already exists. Overwrite? (y/N): ")
        if response.lower() != 'y':
            print("Setup cancelled.")
            return False
        
        # Clear existing tokens from keychain when overwriting
        clear_existing_tokens()
    
    print("You'll need your Box App credentials. Get them from:")
    print("https://app.box.com/developers/console\n")
    
    # Get credentials securely
    client_id = input("Enter your Box Client ID: ").strip()
    if not client_id:
        print("Error: Client ID is required")
        return False
    
    client_secret = getpass.getpass("Enter your Box Client Secret (hidden): ").strip()
    if not client_secret:
        print("Error: Client Secret is required")
        return False
    
    # Validate credential formats
    if not validate_box_credentials(client_id, client_secret):
        print("Please check your credentials and try again.")
        return False
    
    # Get optional settings
    print(f"\nOptional settings (press Enter for defaults):")
    port = input("OAuth redirect port [8080]: ").strip() or "8080"
    mcp_url = input("Box MCP Server URL [https://mcp.box.com]: ").strip() or "https://mcp.box.com"
    
    # Choose security level
    print(f"\nToken Storage Security Options:")
    print("1. Keyring (OS keychain - most secure for persistent storage)")
    print("2. Memory (no persistence - requires re-auth on restart)")
    print("3. Encrypted (encrypted file storage)")
    print("4. Plaintext (development only - not recommended)")
    
    while True:
        choice = input("Choose storage type [1]: ").strip() or "1"
        storage_types = {"1": "keyring", "2": "memory", "3": "encrypted", "4": "plaintext"}
        if choice in storage_types:
            storage_type = storage_types[choice]
            break
        print("Invalid choice. Please enter 1-4.")
    
    # Store client secret securely in keychain
    try:
        import keyring
        keyring.set_password("box-mcp-proxy", "client-secret", client_secret)
        print("✓ Client secret stored in keychain")
    except ImportError:
        print("⚠ Warning: keyring not available, storing client secret in .env file")
        # Fallback to storing in .env if keyring unavailable
        env_secret_line = f"BOX_CLIENT_SECRET={client_secret}\n"
    else:
        # Don't include secret in .env when keyring is available
        env_secret_line = "# BOX_CLIENT_SECRET stored securely in keychain\n"
    
    # Create .env content
    env_content = f"""# Box API Configuration
BOX_CLIENT_ID={client_id}
{env_secret_line}BOX_REDIRECT_PORT={port}
BOX_MCP_SERVER_URL={mcp_url}

# Token Storage Security Options:
# "keyring" - Use OS keychain (most secure for persistent storage)
# "memory" - Memory only, requires re-auth on restart (most secure)
# "encrypted" - Encrypted file storage
# "plaintext" - Plain JSON file (development only)
TOKEN_STORAGE_TYPE={storage_type}
"""
    
    # Write .env file
    try:
        with open(env_path, 'w') as f:
            f.write(env_content)
        
        # Set restrictive permissions on .env file
        os.chmod(env_path, 0o600)
        
        print(f"\n✓ Configuration saved to .env")
        print(f"✓ Storage type: {storage_type}")
        print(f"✓ File permissions: 600 (owner read/write only)")
        
        if storage_type == "memory":
            print("\nNote: Memory storage requires re-authentication on every restart.")
        elif storage_type == "keyring":
            print("\nNote: Tokens will be stored in your OS keychain.")
        
        return True
        
    except (OSError, IOError, PermissionError) as e:
        print(f"Error writing .env file: {e}")
        return False

def check_dependencies():
    """Check if required packages are installed"""
    print("\nChecking dependencies...")
    
    missing = []
    
    # Check required packages
    try:
        import httpx
        import fastapi
        import uvicorn
        from dotenv import load_dotenv
    except ImportError as e:
        missing.append("Basic dependencies")
    
    # Check optional security packages
    try:
        import keyring
        print("✓ keyring available (OS keychain storage)")
    except ImportError:
        print("- keyring not available (run: pip install keyring)")
    
    try:
        import cryptography
        print("✓ cryptography available (encrypted file storage)")
    except ImportError:
        print("- cryptography not available (run: pip install cryptography)")
    
    if missing:
        print(f"\nMissing required dependencies: {missing}")
        print("Run: pip install -r requirements.txt")
        return False
    
    return True

def main():
    """Main setup function"""
    if not setup_virtual_environment():
        return 1
        
    if not check_dependencies():
        return 1
    
    if not create_env_file():
        return 1
    
    print(f"\n=== Setup Complete ===")
    print(f"Next steps:")
    print(f"1. Run the proxy: .venv/bin/python main.py")
    print(f"2. Add the MCP server to your Claude Desktop configuration:")
    venv_python = Path.cwd() / ".venv" / ("Scripts" if os.name == "nt" else "bin") / "python"
    print(f"""
   {{
     "mcpServers": {{
       "box-remote-mcp-proxy": {{
         "command": "{venv_python}",
         "args": ["{Path.cwd()}/main.py"]
       }}
     }}
   }}""")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
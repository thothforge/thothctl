# ThothCTL MCP Service

This module provides a Model Context Protocol (MCP) service for ThothCTL, allowing AI assistants like Kiro and OpenCode to interact with ThothCTL functionality.

## What is MCP?

Model Context Protocol (MCP) is an open protocol that standardizes how applications provide context to Large Language Models (LLMs). MCP enables communication between the system and locally running MCP servers that provide additional tools and resources to extend LLM capabilities.

## Usage

### Programmatic Usage

```python
from thothctl.services.mcp import MCPService, run_server

# Option 1: Use the run_server function
run_server(host="localhost", port=8080)

# Option 2: Use the MCPService class directly
async def start_service():
    service = MCPService(host="localhost", port=8080)
    await service.start()
    
    # Keep the service running
    try:
        while True:
            await asyncio.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        await service.stop()

# Run the async function
import asyncio
asyncio.run(start_service())
```

### CLI Usage

```bash
thothctl mcp server --port 8080 --host localhost
```

## Registering with an AI assistant

Register the server with Kiro CLI or OpenCode (stdio mode, no HTTP server needed):

```bash
thothctl mcp register --client kiro
thothctl mcp register --client opencode --scope workspace
thothctl mcp status            # shows where the server is registered
```

## Available Tools

The MCP server exposes the following ThothCTL commands as tools:

### Project Management
- `thothctl_init_project` - Initialize and setup project configurations
- `thothctl_remove_project` - Remove a project managed by thothctl
- `thothctl_get_projects` - Get list of projects managed by thothctl

### Space Management
- `thothctl_init_space` - Initialize and setup space configurations
- `thothctl_remove_space` - Remove a space managed by thothctl
- `thothctl_get_spaces` - Get list of spaces managed by thothctl
- `thothctl_get_projects_in_space` - Get list of projects in a specific space

### Listing
- `thothctl_list_projects` - List projects managed by thothctl locally
- `thothctl_list_spaces` - List spaces managed by thothctl locally

### Infrastructure Management
- `thothctl_scan` - Scan infrastructure code for security issues
- `thothctl_inventory` - Create Inventory for the iac composition
- `thothctl_generate` - Generate IaC from rules, use cases, and components
- `thothctl_document` - Initialize and setup project documentation
- `thothctl_check` - Check infrastructure code for compliance
- `thothctl_project` - Convert, clean up and manage the current project

### Utility
- `thothctl_version` - Get ThothCTL version

## Architecture

The MCP server follows the HTTP-based MCP protocol:

1. The LLM requests available tools via a POST to `/tools`
2. The server responds with a list of available tools and their parameters
3. The LLM executes a tool via a POST to `/execute` with the tool name and parameters
4. The server executes the corresponding ThothCTL command and returns the results

## Security Considerations

The MCP server is designed to run locally. It does not use TLS.

- **Binding:** it listens on `localhost` by default. Binding to another address prints a warning when no token is set.
- **Browsers:** a request with an `Origin` header is rejected (HTTP 403) unless you allow that origin with `--allow-origin`. When bound to a loopback address, the `Host` header must also be `localhost`, `127.0.0.1` or `::1`, which blocks DNS-rebinding attacks. MCP clients that are not browsers send no `Origin` and are not affected.
- **Authentication:** off by default, because the common case is a local assistant. Set `--auth-token` or `THOTHCTL_MCP_TOKEN` to require `Authorization: Bearer <token>` on every endpoint except `/health`.
- **Exposure:** if you expose the server beyond your machine, set a token and put it behind TLS (a reverse proxy or gateway). The tools run `thothctl` commands as the user that started the server.

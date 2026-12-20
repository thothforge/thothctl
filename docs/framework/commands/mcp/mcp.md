# MCP Command

Use this command to manage the Model Context Protocol (MCP) server for ThothCTL, which allows AI assistants like Kiro, OpenCode and Claude to interact with ThothCTL functionality.

```bash
thothctl mcp --help
Usage: thothctl mcp [OPTIONS] COMMAND [ARGS]...

  Model Context Protocol (MCP) server for ThothCTL

Options:
  --help  Show this message and exit.

Commands:
  register  Register the MCP server with your AI assistant.
  server    Start the MCP server for ThothCTL.
  status    Check the status of the MCP server.
```

## Overview

The Model Context Protocol (MCP) is an open protocol that standardizes how applications provide context to Large Language Models (LLMs). ThothCTL's MCP server enables AI assistants like Kiro and Claude to interact with ThothCTL functionality through natural language, enhancing developer productivity and simplifying complex workflows.

## ThothCTL MCP Server Command

### Overview

The `thothctl mcp server` command starts an MCP server that exposes ThothCTL functionality to AI assistants. This server acts as a bridge between the AI assistant and your local ThothCTL installation.

### Command Options

```bash
Usage: thothctl mcp server [OPTIONS]

  Start the MCP server for ThothCTL.

Options:
  -p, --port INTEGER   Port to run the MCP server on (default: 8080)
  -h, --host TEXT      Host to bind the MCP server to (default: localhost)
  --auth-token TEXT    Require 'Authorization: Bearer <token>' (HTTP mode).
                       Off by default. Also read from THOTHCTL_MCP_TOKEN.
  --allow-origin TEXT  Browser Origin allowed to call the server (repeatable).
                       Default: none.
  --stdio              Run in stdio mode
  --help               Show this message and exit.
```

### Example Usage

Start the MCP server on the default port (8080):

```bash
thothctl mcp server
```

Start the MCP server on a custom port:

```bash
thothctl mcp server -p 9090
```

Require a bearer token (for a shared host, a gateway or AgentCore):

```bash
export THOTHCTL_MCP_TOKEN="$(openssl rand -hex 32)"
thothctl mcp server --host 0.0.0.0 -p 8080
curl -H "Authorization: Bearer $THOTHCTL_MCP_TOKEN" http://HOST:8080/tools
```

## ThothCTL MCP Register Command

### Overview

The `thothctl mcp register` command registers the ThothCTL MCP server with your AI assistant, allowing you to use ThothCTL functionality through natural language queries.

### Command Options

```bash
Usage: thothctl mcp register [OPTIONS]

  Register the MCP server with your AI assistant.

Options:
  -p, --port INTEGER         Port for HTTP mode (default: 8080)
  -n, --name TEXT            Name to register the server as (default: thothctl)
  --force                    Overwrite an existing entry without asking
  --scope [workspace|global] Configuration scope (default: global)
  --client [kiro|opencode]   AI assistant to register with (default: kiro)
  --help                     Show this message and exit.
```

### Example Usage

Register the MCP server running on the default port:

```bash
thothctl mcp register
```

This command will internally use the correct MCP registration syntax:

```bash
kiro-cli mcp add --name thothctl --command "thothctl" --args "mcp" --args "server" --args "--stdio"
```

Register the MCP server running on a custom port:

```bash
thothctl mcp register --port 9090
```

### Registering with OpenCode

[OpenCode](https://opencode.ai) reads MCP servers from the `mcp` key of
`opencode.json` (not `mcpServers`), and a local server's `command` is a single
array. Register ThothCTL with:

```bash
thothctl mcp register --client opencode                    # ~/.config/opencode/opencode.json
thothctl mcp register --client opencode --scope workspace  # ./opencode.json
```

This writes the following entry, preserving your other settings:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "thothctl": {
      "type": "local",
      "command": ["thothctl", "mcp", "server", "--stdio"],
      "enabled": true
    }
  }
}
```

Verify and use it:

```bash
opencode mcp list
opencode run "List all ThothCTL projects"
```

If your config is `opencode.jsonc` (comments allowed), `register` prints the
entry for you to paste instead of rewriting the file.

## ThothCTL MCP Status Command

### Overview

The `thothctl mcp status` command checks if the MCP server is running and provides information about its status.

### Command Options

```bash
Usage: thothctl mcp status [OPTIONS]

  Check the status of the MCP server.

Options:
  --port INTEGER  Port to check for the MCP server (default: 8080)
  --help         Show this message and exit.
```

### Example Usage

Check the status of the MCP server on the default port:

```bash
thothctl mcp status
```

Check the status of the MCP server on a custom port:

```bash
thothctl mcp status --port 9090
```

## Available Tools (26)

The MCP server exposes the following ThothCTL commands as tools for AI assistants:

### Project Management
| Tool | Description |
|------|-------------|
| `thothctl_init_project` | Initialize a new project (terraform, tofu, cdkv2, terragrunt, custom) |
| `thothctl_remove_project` | Remove a project from local tracking |
| `thothctl_list_projects` | List all projects managed by thothctl |
| `thothctl_project_bootstrap` | Bootstrap existing projects with ThothCTL support |
| `thothctl_project_cleanup` | Clean up residual files and directories |
| `thothctl_project_convert` | Convert project to template or between formats |
| `thothctl_project_upgrade` | Upgrade project scaffold from remote template |

### Space Management
| Tool | Description |
|------|-------------|
| `thothctl_init_space` | Initialize a new space |
| `thothctl_remove_space` | Remove a space |
| `thothctl_list_spaces` | List all spaces |
| `thothctl_get_projects_in_space` | Get projects in a specific space |
| `thothctl_list_templates` | List available templates from VCS providers |

### Intent-to-IaC Generation
| Tool | Description |
|------|-------------|
| `thothctl_generate_iac` | Generate governed IaC from natural language intent (see below) |
| `thothctl_generate_stacks` | Generate infrastructure stacks from YAML config |

### Security & Compliance
| Tool | Description |
|------|-------------|
| `thothctl_scan_iac` | Scan IaC for security issues (Checkov, Trivy, KICS, OPA). Parameters: `tools`, `enforcement`, `policy_dir`, `project_type`, `values` (Helm values files inside the project). Tools include `kubeconform`, `kube-linter` and `kyverno` |
| `thothctl_check_environment` | Check development environment tools |
| `thothctl_check_iac` | Check IaC artifacts. Parameters: `check_type` (tfplan, deps, blast-radius, cost-analysis, drift, stack-optimizer, rules), `recursive`, `plan_file`, `tftool` |
| `thothctl_check_project` | Validate project structure. Parameter: `enforcement` |

### Cost & Drift Analysis
| Tool | Description |
|------|-------------|
| `thothctl_cost_analysis` | Estimate AWS costs from Terraform plans or CloudFormation templates |
| `thothctl_drift_detection` | Detect infrastructure drift with tag filtering, policy enforcement, and AI analysis |

### AI-Powered Review
| Tool | Description |
|------|-------------|
| `thothctl_ai_review` | Multi-mode AI security analysis: analyze, decide, improve, orchestrate |

### Infrastructure Tooling
| Tool | Description |
|------|-------------|
| `thothctl_inventory_iac` | Create IaC composition inventory |
| `thothctl_document_iac` | Generate documentation for IaC projects |

### DevSecOps Workflow
| Tool | Description |
|------|-------------|
| `thothctl_workflow_devsecops` | Execute DevSecOps SDLC workflow phases |
| `thothctl_workflow_run` | Execute custom composable YAML workflows |

### Utility
| Tool | Description |
|------|-------------|
| `thothctl_version` | Get ThothCTL version |
| `thothctl_upgrade` | Upgrade thothctl to latest version |

### `thothctl_generate_iac` — Detailed Parameters

This tool generates governed Infrastructure as Code from natural language. It supports scaffold-driven multi-stack composition, plan validation, and blueprint/project output modes.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `intent` | string | (required) | Natural language description of infrastructure to create |
| `project_type` | enum | auto | `auto`, `terraform`, `terraform-terragrunt`, `terragrunt`, `cloudformation`, `cdkv2` |
| `composition` | enum | single | `single` (one stack), `full` (multi-stack project), `incremental` (add to existing) |
| `mode` | enum | project | `blueprint` (template with `#{...}#` placeholders) or `project` (resolved, ready to deploy) |
| `space` | string | — | Space name to load deployment parameters from (for project mode) |
| `self_correct` | boolean | true | Re-prompt AI to fix validation violations |
| `max_iterations` | integer | 5 | Maximum self-correction attempts (capped at 10 for MCP) |
| `plan_validation` | enum | disabled | `disabled`, `per-stack`, `full-project`, `terraform` |

**Security**: MCP calls are **always dry-run** (never write to disk). Intent is sanitized against prompt injection. Call budget capped.

**Example via AI Assistant**:
```
kiro-cli chat "Generate a VPC with 3 private subnets and NAT gateway for production in us-east-1 using terraform-terragrunt composition full mode"
```

## Integration with AI Assistants

After starting the MCP server and registering it with your AI assistant, you can interact with ThothCTL using natural language:

```bash
kiro-cli chat "List all ThothCTL projects"
```

Example interactions:

- "List all projects managed by ThothCTL"
- "Initialize a new Terraform project called my-vpc"
- "Create a Terragrunt project in the production space"
- "Initialize a CDK project with batch mode enabled"
- "Scan my infrastructure code for security issues"
- "Generate IaC for my project"
- "Create an inventory of my infrastructure components"

## Troubleshooting

### Common Issues

#### MCP Server Fails to Load

If you encounter an error like:

```
✗ thothctl has failed to load after 0.02 s
 - No such file or directory (os error 2)
 - run with Q_LOG_LEVEL=trace and see $TMPDIR/qchat for detail
```

This typically means one of the following:

1. **ThothCTL is not in your PATH**: Ensure that ThothCTL is properly installed and available in your system PATH.
   ```bash
   # Verify ThothCTL is in your PATH
   which thothctl
   
   # If not found, add it to your PATH or reinstall
   pip install --user "thothctl[scan]"
   ```

2. **MCP Server is not running**: Start the MCP server before using it with your AI assistant.
   ```bash
   # Start the MCP server in a separate terminal
   thothctl mcp server
   ```

3. **Wrong command in registration**: Verify your registration command.
   ```bash
   # List your registered MCP servers
   kiro-cli mcp list
   
   # Remove incorrect registration if needed
   kiro-cli mcp remove --name thothctl
   
   # Register correctly
   kiro-cli mcp add --name thothctl --command "thothctl" --args "mcp" --args "server" --args "--stdio"
   ```

4. **MCP configuration file is missing or corrupted**: Your AI assistant stores MCP server configurations in JSON files.
   
   **Configuration file locations (Kiro CLI)**:
   - Global Configuration: `~/.kiro/settings/mcp.json` - Applies to all workspaces
   - Workspace Configuration: `.kiro/settings/mcp.json` - Specific to the current workspace (takes precedence over global)

   For **Claude Desktop**, MCP servers are configured in:
   - macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
   - Windows: `%APPDATA%\Claude\claude_desktop_config.json`
   
   ```bash
   # Check if the configuration files exist (Kiro CLI)
   ls -la ~/.kiro/settings/mcp.json  # Global config (Linux/macOS)
   ls -la .kiro/settings/mcp.json    # Workspace config (Linux/macOS)
   
   # View the current configuration
   cat ~/.kiro/settings/mcp.json     # Global config (Linux/macOS)
   cat .kiro/settings/mcp.json       # Workspace config (Linux/macOS)
   
   # If missing or corrupted, recreate it (stdio is the default)
   thothctl mcp register
   # ...or register manually with the Kiro CLI (note the required --stdio flag)
   kiro-cli mcp remove --name thothctl
   kiro-cli mcp add --name thothctl --command "thothctl" --args "mcp" --args "server" --args "--stdio"
   ```

   The MCP configuration file (`mcp.json`) should have the following structure.
   The `--stdio` flag is required — Kiro CLI and Claude talk to the server over
   stdin/stdout, so stdio mode must be enabled explicitly. Without it,
   `thothctl mcp server` starts in HTTP mode and the assistant cannot connect:
   ```json
   {
     "mcpServers": {
       "thothctl": {
         "command": "thothctl",
         "args": ["mcp", "server", "--stdio"]
       }
     }
   }
   ```

   You can manually create or edit this file if needed, but it's recommended to use `thothctl mcp register` (or `kiro-cli mcp add`) to ensure proper formatting.

5. **Detailed debugging**: Run with increased logging.
   ```bash
   kiro-cli chat --verbose "List ThothCTL projects"
   ```

#### Port Already in Use

If you see an error about the port being already in use:

```
Error: Address already in use
```

Try using a different port:

```bash
thothctl mcp server -p 8081
```

And update your registration accordingly:

```bash
kiro-cli mcp remove --name thothctl
kiro-cli mcp add --name thothctl --command "thothctl" --args "mcp" --args "server" --args "-p" --args "8081"
```

## Architecture

ThothCTL MCP exposes two server modes:

```
src/thothctl/services/mcp/
├── stdio_server.py          ← stdio mode (Kiro, Claude, Copilot)
└── simple_http_server.py    ← HTTP mode (network integrations, CI/CD)
```

**Stdio mode** (`thothctl mcp server --stdio`):
- Used by AI coding assistants via MCP protocol over stdin/stdout
- Each tool maps to a subprocess call to the thothctl CLI
- 26 tools at full feature parity

**HTTP mode** (`thothctl mcp server -p 8080`):
- REST endpoints: `GET /tools`, `POST /execute`, `GET /health`
- Requests that carry an `Origin` header are rejected unless allowed with `--allow-origin`
- Optional bearer token (`--auth-token` or `THOTHCTL_MCP_TOKEN`); `/health` stays open
- Same 26 tools via subprocess execution

## Security Considerations

The MCP server is designed to run locally. It does not use TLS.

- **Binding:** it listens on `localhost` by default. Binding to another address prints a warning when no token is set.
- **Browsers:** a request with an `Origin` header is rejected (HTTP 403) unless you allow that origin with `--allow-origin`. When bound to a loopback address, the `Host` header must also be `localhost`, `127.0.0.1` or `::1`, which blocks DNS-rebinding attacks. MCP clients that are not browsers send no `Origin` and are not affected.
- **Authentication:** off by default, because the common case is a local assistant. Set `--auth-token` or `THOTHCTL_MCP_TOKEN` to require `Authorization: Bearer <token>` on every endpoint except `/health`.
- **Exposure:** if you expose the server beyond your machine, set a token and put it behind TLS (a reverse proxy or gateway). The tools run `thothctl` commands as the user that started the server.

## Benefits of MCP Integration

- **Increased Developer Productivity**: Interact with ThothCTL using natural language
- **Simplified Workflows**: Combine multiple ThothCTL commands in a single request
- **Contextual Awareness**: AI assistants can understand the context of your projects
- **Reduced Learning Curve**: New team members can use ThothCTL without memorizing commands
- **Enhanced Collaboration**: Share complex ThothCTL workflows through natural language descriptions

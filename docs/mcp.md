# ThothCTL MCP Integration

![ThothCTL MCP](./img/framework/thothfr.png)

ThothCTL supports the Model Context Protocol (MCP), allowing AI assistants like Kiro, OpenCode and Claude to interact with ThothCTL functionality directly. This integration enhances developer productivity by enabling natural language interactions with your Internal Developer Platform.

## What is MCP?

Model Context Protocol (MCP) is an open protocol that standardizes how applications provide context to Large Language Models (LLMs). MCP enables communication between the system and locally running MCP servers that provide additional tools and resources to extend LLM capabilities.

## MCP Commands

ThothCTL provides several MCP-related commands:

```bash
thothctl mcp [OPTIONS] COMMAND [ARGS]...
```

Available commands:

- `server` - Start the MCP server for ThothCTL
- `register` - Register the MCP server with your AI assistant
- `status` - Check the status of the MCP server

For detailed documentation on each command, see the [MCP Command Documentation](./framework/commands/mcp/mcp.md).

### Starting the MCP Server

To start the ThothCTL MCP server:

```bash
thothctl mcp server -p 8080
```

This will start the MCP server on port 8080 (default).

### Registering with Kiro CLI

To use ThothCTL with Kiro CLI or Claude, you need to register the MCP server.
The easiest way is the built-in command, which writes a stdio-mode config to
`~/.kiro/settings/mcp.json` (or `.kiro/settings/mcp.json` with `--scope workspace`):

```bash
thothctl mcp register
```

Alternatively, register it directly with the Kiro CLI. Note the `--stdio` flag —
it is required so the server speaks MCP over stdin/stdout instead of HTTP:

```bash
kiro-cli mcp add --name thothctl --command "thothctl" --args "mcp" --args "server" --args "--stdio"
```

Once registered, you can interact with ThothCTL through Kiro CLI using natural language:

```bash
kiro-cli chat "List all ThothCTL projects using the MCP integration"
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

### Checking Server Status

To check if the MCP server is running:

```bash
thothctl mcp status
```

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

3. **MCP configuration file is missing or corrupted**: Your AI assistant stores MCP server configurations in JSON files.

   **Configuration file locations (Kiro CLI)**:
   - Global Configuration: `~/.kiro/settings/mcp.json` - Applies to all workspaces
   - Workspace Configuration: `.kiro/settings/mcp.json` - Specific to the current workspace (takes precedence over global)

   For **Claude Desktop**, MCP servers are configured in:
   - macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
   - Windows: `%APPDATA%\Claude\claude_desktop_config.json`

   The MCP configuration file should have this structure. Note the `--stdio`
   flag — Kiro CLI and Claude communicate with the server over stdin/stdout,
   so stdio mode must be enabled explicitly (without it, `thothctl mcp server`
   starts in HTTP mode and the assistant cannot connect):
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

   To recreate the configuration, the simplest way is the built-in registration
   command (stdio is the default and writes to `~/.kiro/settings/mcp.json`):
   ```bash
   thothctl mcp register              # global scope, stdio mode
   thothctl mcp register --scope workspace   # writes .kiro/settings/mcp.json
   ```

   Or register it manually via the Kiro CLI:
   ```bash
   kiro-cli mcp remove --name thothctl
   kiro-cli mcp add --name thothctl --command "thothctl" --args "mcp" --args "server" --args "--stdio"
   ```

For more detailed troubleshooting, see the [MCP Command Documentation](./framework/commands/mcp/mcp.md#troubleshooting).

## Example Interactions

With the MCP server running and registered with your AI assistant, you can use natural language to interact with ThothCTL:

- "List all projects managed by ThothCTL"
- "Scan my infrastructure code for security issues"
- "Generate IaC for my project"
- "Create an inventory of my infrastructure components"
- "Initialize a new project with ThothCTL"
- "Detect drift in my production infrastructure filtered by env=prod"
- "Check if my terraform code has drifted and analyze the risk with AI"
## Available Tools (22)

The MCP server exposes the following ThothCTL commands as tools:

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
| `thothctl_generate_stacks` | Generate infrastructure stacks |
| `thothctl_list_templates` | List available templates from VCS providers |

### Utility
| Tool | Description |
|------|-------------|
| `thothctl_version` | Get ThothCTL version |
| `thothctl_upgrade` | Upgrade thothctl to latest version |

---

### Tool Details

#### `thothctl_cost_analysis`

Estimate AWS infrastructure costs from Terraform plans or CloudFormation templates.

```json
{
  "recursive": true
}
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `recursive` | bool | `false` | Search recursively for plan files |

#### `thothctl_drift_detection`

Detect infrastructure drift with tag filtering, policy enforcement, coverage trending, and AI-powered analysis.

```json
{
  "recursive": true,
  "tftool": "tofu",
  "filter_tags": "env=prod,team=platform",
  "ai_provider": "ollama",
  "ai_model": "llama3"
}
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `recursive` | bool | `false` | Scan subdirectories |
| `tftool` | string | `"tofu"` | `terraform` or `tofu` |
| `filter_tags` | string | `null` | Filter by tags: `env=prod,team=*` |
| `ai_provider` | string | `null` | AI provider: `openai`, `bedrock`, `azure`, `ollama` |
| `ai_model` | string | `null` | Model override: `gpt-4`, `llama3` |

#### `thothctl_ai_review`

AI-powered security analysis and code review for Infrastructure as Code.

```json
{
  "provider": "ollama",
  "mode": "analyze",
  "severity": "high",
  "agents": ["security", "architecture", "fix"]
}
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `provider` | string | — | `openai`, `bedrock`, `azure`, `ollama` |
| `mode` | string | `"analyze"` | `analyze`, `decide`, `improve`, `orchestrate` |
| `severity` | string | — | Min severity for fix generation (improve mode) |
| `agents` | array | all | Agents to run in orchestrate mode |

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

## Space Management

The space management features allow you to:

- Create logical groupings of projects
- Share credentials and configurations across projects in the same space
- Maintain consistent version control, terraform, and orchestration settings
- Simplify management of related projects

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

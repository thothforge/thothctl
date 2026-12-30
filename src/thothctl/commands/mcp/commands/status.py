"""MCP status command."""

import json
import os

import click
import psutil
import requests

from ....core.cli_ui import CliUI
from ....core.commands import ClickCommand
from .register import opencode_config_path


class MCPStatusCommand(ClickCommand):
    """Command to check the status of the MCP server."""

    def __init__(self):
        super().__init__()
        self.ui = CliUI()

    def _execute(self, port, name="thothctl", client=None):
        """Execute the status command."""
        self.ui.print_info(f"Checking MCP server status on port {port}...")

        # Check if there's a PID file
        pid_file = os.path.expanduser(f"~/.thothctl/mcp/server_{port}.pid")
        if os.path.exists(pid_file):
            try:
                with open(pid_file, "r") as f:
                    pid = int(f.read().strip())
                self.ui.print_info(f"Found PID file with process ID: {pid}")

                # Check if the process is running
                try:
                    process = psutil.Process(pid)
                    if process.is_running():
                        cmdline = " ".join(process.cmdline())
                        if (
                            "thothctl" in cmdline
                            and "mcp" in cmdline
                            and "server" in cmdline
                        ):
                            self.ui.print_success(
                                f"MCP server process (PID {pid}) is running"
                            )
                        else:
                            self.ui.print_warning(
                                f"Process with PID {pid} is running but doesn't appear to be an MCP server"
                            )
                    else:
                        self.ui.print_warning(f"Process with PID {pid} is not running")
                except psutil.NoSuchProcess:
                    self.ui.print_warning(f"Process with PID {pid} does not exist")
                    self.ui.print_warning(f"PID file may be stale: {pid_file}")
            except Exception as e:
                self.ui.print_warning(f"Error reading PID file: {str(e)}")

        # Check if the server is running
        try:
            with self.ui.status_spinner("Connecting to MCP server..."):
                response = requests.get(f"http://localhost:{port}/health", timeout=2)

            if response.status_code == 200:
                data = response.json()
                self.ui.print_success("MCP server is running")
                self.ui.print_info(f"Version: {data.get('version', 'unknown')}")
                self.ui.print_info(f"Status: {data.get('status', 'unknown')}")
            else:
                self.ui.print_error(
                    f"MCP server returned status code {response.status_code}"
                )
        except requests.exceptions.ConnectionError:
            self.ui.print_warning(
                f"No HTTP MCP server on port {port}. This is fine for stdio clients "
                "(Kiro, OpenCode), which start the server themselves."
            )
        except Exception as e:
            self.ui.print_error(f"Error checking MCP server status: {str(e)}")

        return self._check_registrations(name, client)

    # ── client registrations ────────────────────────────────────────────────

    def _check_registrations(self, name, client):
        """Report which AI clients have the server registered.

        Without ``--client`` this is informational and never fails. With
        ``--client X`` the command exits 1 when X has no registration.
        """
        clients = [client] if client else ["kiro", "opencode"]

        self.ui.print_info("\nClient registrations:")
        registered = {}
        for item in clients:
            found, note = find_registration(item, name)
            registered[item] = bool(found)
            label = CLIENT_LABELS[item]
            if found:
                for scope, path in found:
                    self.ui.print_success(f"{label}: '{name}' registered ({scope}: {path})")
            else:
                self.ui.print_warning(f"{label}: '{name}' is not registered. {note}")

        if client and not registered[client]:
            raise click.exceptions.Exit(1)


CLIENT_LABELS = {"kiro": "Kiro CLI", "opencode": "OpenCode"}


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None


def find_registration(client, name, cwd=None):
    """Return ``([(scope, config_path), ...], note)`` for ``name`` in ``client``'s config."""
    cwd = cwd or os.getcwd()
    found = []

    if client == "kiro":
        locations = [
            ("workspace", os.path.join(cwd, ".kiro", "settings", "mcp.json")),
            ("global", os.path.expanduser("~/.kiro/settings/mcp.json")),
        ]
        for scope, path in locations:
            data = _read_json(path) if os.path.isfile(path) else None
            if isinstance(data, dict) and name in (data.get("mcpServers") or {}):
                found.append((scope, path))
        return found, "Register it with `thothctl mcp register --client kiro`."

    if client == "opencode":
        note = "Register it with `thothctl mcp register --client opencode`."
        for scope in ("workspace", "global"):
            path = opencode_config_path(scope, cwd if scope == "workspace" else None)
            if not os.path.isfile(path):
                continue
            if path.endswith(".jsonc"):
                note = f"{path} is JSONC and cannot be verified automatically."
                continue
            data = _read_json(path)
            if isinstance(data, dict) and name in (data.get("mcp") or {}):
                found.append((scope, path))
        return found, note

    return [], f"Unknown client: {client}"


# Create the Click command
cli = MCPStatusCommand.as_click_command(name="status")(
    click.option(
        "-p",
        "--port",
        type=int,
        default=8080,
        help="Port the MCP server is running on (HTTP mode)",
    ),
    click.option(
        "-n",
        "--name",
        default="thothctl",
        show_default=True,
        help="Name the server was registered under",
    ),
    click.option(
        "--client",
        type=click.Choice(["kiro", "opencode"]),
        default=None,
        help="Verify the registration for one client and exit 1 if it is missing. "
        "Without it, both Kiro and OpenCode are reported and the command never fails.",
    ),
)

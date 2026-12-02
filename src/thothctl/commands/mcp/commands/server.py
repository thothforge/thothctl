"""MCP server command."""

import click

from ....core.cli_ui import CliUI
from ....core.commands import ClickCommand
from ....services.mcp import run_server


class MCPServerCommand(ClickCommand):
    """Command to start the MCP server for ThothCTL."""

    def __init__(self):
        super().__init__()
        self.ui = CliUI()

    def _execute(self, port, host, stdio, auth_token=None, allow_origin=()):
        """Execute the MCP server command."""
        if stdio:
            import asyncio

            # Use Amazon Q compatible server as default for stdio mode
            from ....services.mcp.stdio_server import serve_amazon_q

            # Don't print anything in stdio mode - it breaks MCP protocol
            asyncio.run(serve_amazon_q())
        else:
            # Run in HTTP mode
            with self.ui.status_spinner(f"Starting MCP server on {host}:{port}..."):
                self.ui.print_info(f"Starting ThothCTL MCP server on {host}:{port}")
                self.ui.print_info(
                    f"Health check will be available at: http://{host}:{port}/health"
                )
                self.ui.print_info(
                    f"MCP endpoint will be available at: http://{host}:{port}/mcp/v1"
                )
                self.ui.print_info(
                    f"To stop the server, use: thothctl mcp stop --port {port}"
                )
                run_server(
                    host=host,
                    port=port,
                    auth_token=auth_token,
                    allowed_origins=list(allow_origin),
                )


# Create the Click command
cli = MCPServerCommand.as_click_command(name="server")(
    click.option(
        "-p",
        "--port",
        type=int,
        default=8080,
        help="Port to run the MCP server on",
    ),
    click.option(
        "-h",
        "--host",
        type=str,
        default="localhost",
        help="Host to bind the MCP server to",
    ),
    click.option(
        "--auth-token",
        type=str,
        default=None,
        envvar="THOTHCTL_MCP_TOKEN",
        help="Require 'Authorization: Bearer <token>' (HTTP mode). Off by default.",
    ),
    click.option(
        "--allow-origin",
        multiple=True,
        help="Browser Origin allowed to call the server (repeatable). Default: none.",
    ),
    click.option(
        "--stdio",
        is_flag=True,
        help="Run in stdio mode (default for Amazon Q compatibility)",
    ),
)

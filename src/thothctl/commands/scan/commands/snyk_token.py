import getpass
import os

import click

from ....core.commands import ClickCommand
from ....services.scan.snyk_support import SNYK_CREDENTIAL_TYPE
from ....utils.crypto import save_credentials


class SnykTokenCommand(ClickCommand):
    """Store a Snyk API token, encrypted, in a space."""

    def validate(self, **kwargs) -> bool:
        return True

    def _execute(self, space: str, **kwargs) -> None:
        if not space:
            from ....common.common import get_active_space

            space = get_active_space()
        if not space:
            raise click.UsageError("No space given and no active space. Use --space.")

        token = os.environ.get("SNYK_TOKEN") or getpass.getpass("Snyk API token: ")
        if not token.strip():
            raise click.UsageError("The token is empty.")
        password = os.environ.get("THOTH_SPACE_PASSWORD") or getpass.getpass(
            "Password to encrypt the token: "
        )
        path = save_credentials(
            space_name=space,
            credentials={"type": "snyk", "token": token.strip()},
            credential_type=SNYK_CREDENTIAL_TYPE,
            password=password,
        )
        click.echo(f"Snyk token saved to {path}")
        click.echo(
            "Scans use it when SNYK_TOKEN is not set. In CI, export THOTH_SPACE_PASSWORD "
            "to decrypt it, or set SNYK_TOKEN directly."
        )


cli = SnykTokenCommand.as_click_command(
    help="Save a Snyk API token (encrypted) in a space for `scan iac -t snyk`. "
    "Reads SNYK_TOKEN and THOTH_SPACE_PASSWORD from the environment when set, "
    "otherwise prompts."
)(
    click.option(
        "--space",
        default=None,
        help="Space that stores the token (default: the active space)",
    ),
)

import json
from pathlib import Path

import click

from ....core.commands import ClickCommand
from ....services.project.metrics.dora import collect


class MetricsCommand(ClickCommand):
    """Report DORA delivery metrics derived from git release tags."""

    def validate(self, **kwargs) -> bool:
        if kwargs.get("window_days", 90) < 1:
            raise click.BadParameter("--window-days must be at least 1")
        return True

    def _execute(
        self,
        window_days: int,
        tag_pattern: str,
        failure_window_days: int,
        output_format: str,
        output: str,
        **kwargs,
    ) -> None:
        ctx = click.get_current_context()
        directory = ctx.obj.get("CODE_DIRECTORY") or "."
        try:
            report = collect(directory, window_days, tag_pattern, failure_window_days)
        except RuntimeError as exc:
            raise click.ClickException(str(exc)) from exc

        data = report.to_dict()
        if output:
            Path(output).write_text(json.dumps(data, indent=2), encoding="utf-8")
        if output_format == "json":
            click.echo(json.dumps(data, indent=2))
            return

        def fmt(value, unit=""):
            return "n/a" if value is None else f"{value}{unit}"

        click.echo(f"DORA metrics, last {window_days} days (tags: {tag_pattern})")
        click.echo(f"  Releases:                {report.releases}")
        click.echo(f"  Deployment frequency:    {fmt(report.deployment_frequency_per_week, ' /week')}")
        click.echo(
            f"  Lead time for changes:   median {fmt(report.lead_time_hours_median, ' h')}"
            f", p90 {fmt(report.lead_time_hours_p90, ' h')}"
        )
        rate = report.change_failure_rate
        click.echo(f"  Change failure rate:     {fmt(None if rate is None else f'{rate:.1%}')}")
        click.echo(f"  Time to restore (median): {fmt(report.time_to_restore_hours_median, ' h')}")
        click.echo(f"  Band (frequency + lead time): {fmt(report.classification)}")
        for note in report.notes:
            click.echo(f"  Note: {note}")


cli = MetricsCommand.as_click_command(
    help="Report DORA metrics (deployment frequency, lead time, change failure rate, "
    "time to restore) from git release tags."
)(
    click.option("--window-days", default=90, show_default=True, type=int),
    click.option(
        "--tag-pattern",
        default="v*",
        show_default=True,
        help="Glob for release tags.",
    ),
    click.option(
        "--failure-window-days",
        default=7,
        show_default=True,
        type=int,
        help="A release counts as failed if a revert/hotfix release follows within this many days.",
    ),
    click.option(
        "--format",
        "output_format",
        type=click.Choice(["table", "json"]),
        default="table",
        show_default=True,
    ),
    click.option("--output", default=None, help="Also write the JSON report to this path."),
)

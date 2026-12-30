"""Git-derived DORA metrics (R5.1, first slice).

All four metrics are computed from git history alone. A *release* is a tag that
matches ``tag_pattern``. Because git does not know about incidents, two of the
metrics are proxies and the report says so:

* change failure rate: share of releases that a later release in the next
  ``failure_window_days`` fixed, detected by a revert/hotfix/rollback commit
  subject in that later release.
* time to restore: time from a failed release to the release that fixed it.

CI runs, scan history and golden-path adoption are not read yet.
"""

import fnmatch
import re
import statistics
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

FAILURE_SUBJECT = re.compile(r"\b(revert|hotfix|rollback|roll back)\b", re.IGNORECASE)


@dataclass
class Release:
    tag: str
    date: datetime
    commits: List["Commit"] = field(default_factory=list)


@dataclass
class Commit:
    sha: str
    date: datetime
    subject: str


@dataclass
class DoraReport:
    window_days: int
    tag_pattern: str
    releases: int
    deployment_frequency_per_week: Optional[float]
    lead_time_hours_median: Optional[float]
    lead_time_hours_p90: Optional[float]
    change_failure_rate: Optional[float]
    time_to_restore_hours_median: Optional[float]
    failed_releases: List[str]
    classification: Optional[str]
    notes: List[str]

    def to_dict(self) -> Dict:
        return asdict(self)


def _git(repo: str, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def _parse_ts(value: str) -> datetime:
    return datetime.fromtimestamp(int(value), tz=timezone.utc)


def load_releases(repo: str, tag_pattern: str = "v*") -> List[Release]:
    """Return releases oldest first, each with the commits it introduced."""
    # %(creatordate) falls back to the commit date for lightweight tags.
    out = _git(
        repo,
        "for-each-ref",
        "--sort=creatordate",
        "--format=%(refname:short)|%(creatordate:unix)",
        "refs/tags",
    )
    tags = []
    for line in out.splitlines():
        name, ts = line.rsplit("|", 1)
        if fnmatch.fnmatch(name, tag_pattern):
            tags.append((name, _parse_ts(ts)))

    releases: List[Release] = []
    previous: Optional[str] = None
    for name, date in tags:
        commits = []
        # The first release has no baseline, so its commits are not attributed.
        if previous:
            log = _git(repo, "log", "--format=%H|%ct|%s", f"{previous}..{name}")
            for row in log.splitlines():
                sha, ts, subject = row.split("|", 2)
                commits.append(Commit(sha, _parse_ts(ts), subject))
        releases.append(Release(name, date, commits))
        previous = name
    return releases


def _percentile(values: List[float], pct: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round(pct * (len(ordered) - 1))))
    return ordered[index]


def classify(report_freq: Optional[float], lead_hours: Optional[float]) -> Optional[str]:
    """Rough DORA performance band from frequency and lead time only."""
    if report_freq is None or lead_hours is None:
        return None
    if report_freq >= 7 and lead_hours <= 24:
        return "elite"
    if report_freq >= 1 and lead_hours <= 24 * 7:
        return "high"
    if report_freq >= 0.25 and lead_hours <= 24 * 30:
        return "medium"
    return "low"


def compute_dora(
    releases: List[Release],
    window_days: int = 90,
    tag_pattern: str = "v*",
    failure_window_days: int = 7,
    now: Optional[datetime] = None,
) -> DoraReport:
    now = now or datetime.now(tz=timezone.utc)
    cutoff = now - timedelta(days=window_days)
    in_window = [r for r in releases if r.date >= cutoff]
    notes = [
        "Derived from git tags only. Change failure rate and time to restore are "
        "proxies based on revert/hotfix/rollback commit subjects.",
    ]

    if not in_window:
        notes.append(
            f"No tags matching '{tag_pattern}' in the last {window_days} days."
        )
        return DoraReport(
            window_days, tag_pattern, 0, None, None, None, None, None, [], None, notes
        )

    frequency = len(in_window) / (window_days / 7)

    lead_hours = [
        max((r.date - c.date).total_seconds(), 0) / 3600
        for r in in_window
        for c in r.commits
    ]
    lead_median = statistics.median(lead_hours) if lead_hours else None
    lead_p90 = _percentile(lead_hours, 0.9) if lead_hours else None

    # A release failed when the next release, shipped within the failure window,
    # contains a revert/hotfix/rollback commit.
    failed: List[str] = []
    restore_hours: List[float] = []
    for index, release in enumerate(releases[:-1]):
        if release.date < cutoff:
            continue
        nxt = releases[index + 1]
        within = (nxt.date - release.date) <= timedelta(days=failure_window_days)
        if within and any(FAILURE_SUBJECT.search(c.subject) for c in nxt.commits):
            failed.append(release.tag)
            restore_hours.append((nxt.date - release.date).total_seconds() / 3600)

    return DoraReport(
        window_days=window_days,
        tag_pattern=tag_pattern,
        releases=len(in_window),
        deployment_frequency_per_week=round(frequency, 2),
        lead_time_hours_median=round(lead_median, 1) if lead_median is not None else None,
        lead_time_hours_p90=round(lead_p90, 1) if lead_p90 is not None else None,
        change_failure_rate=round(len(failed) / len(in_window), 3),
        time_to_restore_hours_median=(
            round(statistics.median(restore_hours), 1) if restore_hours else None
        ),
        failed_releases=failed,
        classification=classify(frequency, lead_median),
        notes=notes,
    )


def collect(
    repo: str,
    window_days: int = 90,
    tag_pattern: str = "v*",
    failure_window_days: int = 7,
) -> DoraReport:
    releases = load_releases(repo, tag_pattern)
    return compute_dora(releases, window_days, tag_pattern, failure_window_days)

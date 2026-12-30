"""Tests for git-derived DORA metrics (R5.1)."""

import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from thothctl.services.project.metrics.dora import (
    Commit,
    Release,
    classify,
    collect,
    compute_dora,
)

NOW = datetime(2027, 1, 31, tzinfo=timezone.utc)


def rel(tag, days_ago, commits=()):
    date = NOW - timedelta(days=days_ago)
    return Release(
        tag,
        date,
        [Commit(f"{tag}{i}", date - timedelta(hours=h), s) for i, (h, s) in enumerate(commits)],
    )


def test_frequency_and_lead_time():
    releases = [
        rel("v1", 20),
        rel("v2", 10, [(10, "feat a"), (30, "feat b")]),
        rel("v3", 3, [(2, "feat c")]),
    ]
    r = compute_dora(releases, window_days=28, now=NOW)
    assert r.releases == 3
    assert r.deployment_frequency_per_week == pytest.approx(0.75)
    assert r.lead_time_hours_median == 10.0
    assert r.change_failure_rate == 0.0


def test_failed_release_detected_from_revert_in_next_release():
    releases = [
        rel("v1", 10),
        rel("v2", 8, [(5, "feat")]),
        rel("v3", 7, [(3, "Revert \"feat\"")]),
    ]
    r = compute_dora(releases, window_days=30, now=NOW)
    assert r.failed_releases == ["v2"]
    assert r.change_failure_rate == pytest.approx(1 / 3, abs=0.001)
    assert r.time_to_restore_hours_median == 24.0


def test_revert_outside_failure_window_is_not_counted():
    releases = [rel("v1", 30), rel("v2", 10, [(1, "revert x")])]
    r = compute_dora(releases, window_days=60, failure_window_days=7, now=NOW)
    assert r.failed_releases == []


def test_no_releases_in_window():
    r = compute_dora([rel("v1", 400)], window_days=90, now=NOW)
    assert r.releases == 0
    assert r.deployment_frequency_per_week is None
    assert r.classification is None


def test_classify_bands():
    assert classify(10, 5) == "elite"
    assert classify(2, 48) == "high"
    assert classify(0.5, 24 * 20) == "medium"
    assert classify(0.1, 24 * 90) == "low"


def test_collect_from_real_git_repo(tmp_path):
    def git(*args, env=None):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True, env=env)

    git("init", "-q")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    import os

    def commit(msg, when):
        env = {**os.environ, "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
        git("commit", "--allow-empty", "-q", "-m", msg, env=env)

    def tag(name, when):
        env = {**os.environ, "GIT_COMMITTER_DATE": when}
        git("tag", "-a", name, "-m", name, env=env)

    now = datetime.now(tz=timezone.utc)
    iso = lambda d: (now - timedelta(days=d)).isoformat()
    commit("init", iso(10))
    tag("v0.1.0", iso(10))
    commit("feat x", iso(5))
    tag("v0.2.0", iso(4))
    commit("hotfix x", iso(3))
    tag("v0.2.1", iso(3))

    r = collect(str(tmp_path), window_days=30)
    assert r.releases == 3
    assert r.failed_releases == ["v0.2.0"]
    assert r.lead_time_hours_median is not None


def test_collect_outside_repo_raises(tmp_path):
    with pytest.raises(RuntimeError):
        collect(str(tmp_path / "nope"))

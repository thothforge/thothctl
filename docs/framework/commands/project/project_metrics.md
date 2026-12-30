# Project Metrics

`thothctl project metrics` reports the four DORA delivery metrics from the git release tags of the current project. It needs no CI access.

```bash
thothctl project metrics                       # last 90 days, tags matching v*
thothctl project metrics --window-days 180 --tag-pattern 'release-*'
thothctl project metrics --format json --output metrics.json
```

| Option | Default | Meaning |
|--------|---------|---------|
| `--window-days` | 90 | Only releases tagged in this window count. |
| `--tag-pattern` | `v*` | Glob that identifies release tags. |
| `--failure-window-days` | 7 | A release counts as failed if the next release ships within this many days and contains a revert, hotfix or rollback commit. |
| `--format` | `table` | `table` or `json`. |
| `--output` | none | Also write the JSON report to a file. |

## How each metric is computed

| Metric | Computation |
|--------|-------------|
| Deployment frequency | Releases in the window divided by weeks in the window. |
| Lead time for changes | Time from each commit to the tag of the release that first contains it. Median and p90. The first tag in the repository has no baseline, so its commits are not counted. |
| Change failure rate | Failed releases divided by releases in the window. Proxy: see the failure window above. |
| Time to restore | Time from a failed release to the release that fixed it. Median. Proxy. |

The band (`elite`, `high`, `medium`, `low`) uses frequency and lead time only.

## Limits

- Commit subjects are the only failure signal. A team that does not name reverts and hotfixes this way will see a failure rate near zero.
- Tags stand in for deployments. If a tag is not a deployment, the numbers are release metrics.
- CI runs, scan history, golden-path adoption and SPACE dimensions are not read yet. They remain open under R5.1.

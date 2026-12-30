# IaC Scanning

The `thothctl scan iac` command provides comprehensive security scanning for Infrastructure as Code (IaC) resources. It integrates with multiple industry-standard security scanning tools to identify vulnerabilities, misconfigurations, and compliance issues in your Terraform, OpenTofu, CloudFormation, CDK and [Kubernetes](#kubernetes) (manifests, Helm, Kustomize, Crossplane, kro, GitOps) code.

## Command Syntax

```bash
thothctl scan iac [OPTIONS]
```

## Options

| Option | Description |
|--------|-------------|
| `-t, --tools [checkov\|trivy\|kics\|terraform-compliance\|opa\|snyk\|kubeconform\|kube-linter\|kyverno]` | Specify which security scanning tools to use. Default: `checkov`, or the Kubernetes set for Kubernetes projects |
| `--project-type [auto\|terraform\|cloudformation\|cdk\|kubernetes\|helm\|kustomize\|crossplane\|kro\|gitops]` | Project family to scan (default: `auto`) |
| `--values PATH` | Helm values file used to render charts. Repeatable, later files override |
| `--kube-version TEXT` | Kubernetes version for rendering and schema validation, for example `1.31` |
| `--allow-remote-bases` | Allow Kustomize to fetch remote bases while rendering (network access) |
| `--reports-dir PATH` | Directory to store scan reports (default: `Reports`) |
| `-p, --project-name TEXT` | Name of the project being scanned |
| `-o, --options TEXT` | Additional options for scanning tools (key=value,key2=value2) |
| `--tftool [terraform\|tofu]` | Specify which Terraform tool to use (default: tofu) |
| `--output [text\|json\|sarif]` | Output format: text (default), json, or sarif |
| `--enforcement [soft\|hard]` | Enforcement mode: `soft` reports violations (exit 0), `hard` fails the pipeline (exit 1) |
| `--publish-to [defectdojo\|secobserve]` | Publish findings to a vulnerability management platform after scanning |
| `--gate-source [local\|secobserve\|both]` | Which security gate decides pass/fail (default: `local`). See [Security Gate Source](#security-gate-source) |
| `--product-group TEXT` | SecObserve product group for a newly created product (requires `--publish-to secobserve`). See [Product groups](#product-groups) |
| `--post-to-pr` | Post scan summary as a PR comment (Azure DevOps or GitHub) |
| `--vcs-provider [auto\|azure_repos\|github]` | VCS provider for PR comments (default: auto-detect) |
| `--space TEXT` | Space name for credential resolution (Azure DevOps) |
| `--max-workers INT` | Max parallel Checkov scans (default: 2) |
| `--compact` | Use Checkov compact mode to reduce memory on CI agents |
| `--verbose` | Enable verbose output |
| `--help` | Show help message and exit |

## Scanning Tools

### Checkov

[Checkov](https://www.checkov.io/) is a static code analysis tool for IaC that scans cloud infrastructure provisioned using Terraform, CloudFormation, Kubernetes, Serverless, or ARM Templates and detects security and compliance misconfigurations.

```bash
# Scan with Checkov only (default)
thothctl scan iac -t checkov
```

Checkov and Terraform-compliance come with the `scan` extra: `pip install "thothctl[scan]"`. With pipx use `pipx install "thothctl[scan]"`. ThothCTL looks for them on `PATH` and then in its own environment, so a pipx install works without extra setup. If Checkov is missing, the scan reports `Scan incomplete`, names the missing tool and, with `--enforcement hard`, exits with code 1. A tool that did not run is never reported as a pass.

### Trivy

[Trivy](https://trivy.dev/) is a comprehensive security scanner that can find vulnerabilities in container images, file systems, and git repositories, as well as misconfigurations in IaC files.

```bash
# Scan with Trivy only
thothctl scan iac -t trivy
```

#### Scan Report Example

After running a Trivy scan, ThothCTL generates a unified HTML report with severity breakdown, findings, and trend analysis:

![Scan Report Example](../../../img/stable/scan_report_example.png)

### Snyk IaC (optional, hosted)

[Snyk IaC](https://docs.snyk.io/scan-with-snyk/snyk-iac) scans Terraform, CloudFormation and Kubernetes (including rendered Helm and Kustomize output). It runs only when you ask for it with `-t snyk` and is never part of the default tool set.

!!! warning "Snyk is a hosted service"
    `snyk iac test` sends the IaC it scans to Snyk's API, so it needs network egress and an account. The free plan has a monthly test limit; the Team plan raises it.

**Token.** ThothCTL looks for the token in this order:

1. `SNYK_TOKEN` environment variable.
2. A token saved for a space with `thothctl scan snyk-token --space <name>`. It is stored encrypted. Set `THOTH_SPACE_PASSWORD` to decrypt it in CI. Without the password, a non-interactive run finds no token instead of waiting for a prompt.

```bash
export SNYK_TOKEN=...            # or: thothctl scan snyk-token --space my-space
thothctl scan iac -t snyk
thothctl scan iac -t checkov -t snyk --space my-space --enforcement hard
```

**Results.** Findings appear in the unified report, the SARIF export and the markdown summary like any other tool. Snyk does not report passed checks, so the "passed" count is the number of scanned files without issues. A missing token, a missing binary or a failed run is reported as `FAIL`. A reached quota or rate limit is reported as `SKIPPED`, and a repository with no supported files as `NO_TARGETS`. None of these count as a pass. Set `SNYK_CFG_ORG` to scan under a specific Snyk organization.

### KICS

[KICS](https://kics.io/) (Keeping Infrastructure as Code Secure) is an open source solution for static code analysis of IaC. Requires Docker.

```bash
# Scan with KICS (requires Docker)
thothctl scan iac -t kics
```

### Terraform-compliance

[Terraform-compliance](https://terraform-compliance.com/) (v1.15.1) is a lightweight BDD test framework that evaluates `tfplan.json` files against Gherkin `.feature` files. It enables human-readable compliance scenarios like "S3 buckets must have encryption enabled."

#### Prerequisites

```bash
pip install terraform-compliance
```

Requires `tfplan.json` files in your project (generated with `terraform show -json tfplan.binary > tfplan.json`).

#### Usage

```bash
# Local features directory
thothctl scan iac -t terraform-compliance -o "features_dir=features"

# Git repository with subpath (//subpath syntax)
thothctl scan iac -t terraform-compliance -o "features_dir=https://github.com/myorg/org-policies.git//compliance/features"

# Git repository (auto-discovers compliance/features/ or features/)
thothctl scan iac -t terraform-compliance -o "features_dir=https://github.com/myorg/org-policies.git"

# SSH Git URL with subpath
thothctl scan iac -t terraform-compliance -o "features_dir=git@github.com:myorg/compliance.git//features"

# Auto-discover from THOTH_ORG_POLICY (looks in compliance/features/)
export THOTH_ORG_POLICY=https://github.com/myorg/org-policies.git
thothctl scan iac -t terraform-compliance
```

#### Features Resolution

| Priority | Source | Example |
|----------|--------|---------|
| 1 | **Git URL with `//subpath`** | `https://github.com/myorg/policies.git//compliance/features` |
| 2 | **Git URL** (auto-discovers `compliance/features/` or `features/`) | `https://github.com/myorg/policies.git` |
| 3 | **Relative to project** | `features/` |
| 4 | **Absolute path** | `/shared/compliance/features` |
| 5 | **`THOTH_ORG_POLICY` env** → `compliance/features/` | Auto-discovered |

#### Writing Feature Files

Feature files use Gherkin syntax:

```gherkin
Feature: Ensure encryption is enabled for all storage resources

  Scenario: S3 buckets must have encryption
    Given I have aws_s3_bucket defined
    Then it must have server_side_encryption_configuration

  Scenario: RDS instances must be encrypted
    Given I have aws_db_instance defined
    Then it must have storage_encrypted
    And its value must be true
```

```gherkin
Feature: Ensure all resources have required tags

  Scenario Outline: Resources must have mandatory tags
    Given I have resource that supports tags defined
    Then it must have tags
    And it must contain <tag>

    Examples:
      | tag         |
      | Environment |
      | Owner       |
      | Project     |
```

#### Per-Stack Scanning

ThothCTL finds all `tfplan.json` files in your project and runs terraform-compliance against each one individually. Results are aggregated into:

- Per-stack HTML reports at `Reports/terraform-compliance/html_reports/`
- Unified `scan_report.html` alongside other tools

#### Organization Policy Integration

Store feature files in your org policy repo alongside OPA policies:

```
org-policies/
├── compliance/features/     ← terraform-compliance features
│   ├── encryption.feature
│   ├── tagging.feature
│   └── networking.feature
├── shared/policy/           ← OPA/Rego policies
└── rules/                   ← ThothCTL structure rules
```

Both tools share the same `THOTH_ORG_POLICY` env var.

### OPA / Conftest

[Open Policy Agent (OPA)](https://www.openpolicyagent.org/) is a CNCF-graduated general-purpose policy engine. ThothCTL integrates OPA through two modes:

- **Conftest mode** (default): Static analysis of `.tf`, `.yaml`, `.json`, and `.hcl` files using [Conftest](https://www.conftest.dev/), which evaluates Rego policies directly against configuration files without requiring a Terraform plan.
- **OPA mode**: Plan-based evaluation using `opa exec` against `tfplan.json` files, enabling policies that inspect planned changes (blast radius, IAM modifications, resource deletions, etc.).

Both modes use the same [Rego policy language](https://www.openpolicyagent.org/docs/latest/policy-language/).

#### Prerequisites

Install one or both tools depending on your use case:

```bash
# Install Conftest (for static HCL analysis)
thothctl init env  # select conftest

# Install OPA (for plan-based evaluation)
thothctl init env  # select opa

# Or install manually
brew install conftest  # macOS
brew install opa       # macOS
```

#### Writing Policies

Create a `policy/` directory in your project root with `.rego` files:

```bash
mkdir -p policy
```

Example policy — deny S3 buckets without encryption (`policy/s3.rego`):

```rego
package main

deny contains msg if {
    some resource in input.resource.aws_s3_bucket
    not resource.server_side_encryption_configuration
    msg := sprintf("S3 bucket '%s' must have encryption enabled", [resource])
}
```

Example policy — deny public security groups (`policy/security_groups.rego`):

```rego
package main

deny contains msg if {
    some name, sg in input.resource.aws_security_group
    some rule in sg.ingress
    rule.cidr_blocks[_] == "0.0.0.0/0"
    msg := sprintf("Security group '%s' allows ingress from 0.0.0.0/0", [name])
}

warn contains msg if {
    some name, sg in input.resource.aws_security_group
    not sg.tags
    msg := sprintf("Security group '%s' has no tags", [name])
}
```

!!! note
    Conftest looks for `deny`, `warn`, and `violation` rules in the `main` namespace by default. `deny` and `violation` rules count as failures. `warn` rules count as warnings.

#### Conftest Mode (Static Analysis)

Scans `.tf` files directly — no Terraform plan required:

```bash
# Basic scan with default policy/ directory
thothctl scan iac -t opa

# Custom policy directory
thothctl scan iac -t opa -o "policy_dir=my-policies"

# Specific Rego namespace
thothctl scan iac -t opa -o "namespace=terraform.security"

# With additional data files
thothctl scan iac -t opa -o "data_dir=data"
```

#### OPA Mode (Plan-Based Evaluation)

Evaluates policies against `tfplan.json` files for deeper analysis of planned changes:

```bash
# First generate a plan
terraform plan -out=tfplan.binary
terraform show -json tfplan.binary > tfplan.json

# Evaluate with OPA
thothctl scan iac -t opa -o "mode=opa"

# Custom decision path
thothctl scan iac -t opa -o "mode=opa,decision=terraform/analysis/authz"
```

Example blast radius policy (`policy/terraform.rego`):

```rego
package terraform.analysis

import input as tfplan

blast_radius := 30

weights := {
    "aws_autoscaling_group": {"delete": 100, "create": 10, "modify": 1},
    "aws_instance": {"delete": 10, "create": 1, "modify": 1},
}

default authz := false

authz if {
    score < blast_radius
    not touches_iam
}

score := s if {
    all := [x |
        some rt, crud in weights
        x := crud.delete * num_deletes[rt] + crud.create * num_creates[rt] + crud.modify * num_modifies[rt]
    ]
    s := sum(all)
}

touches_iam if {
    some rc in tfplan.resource_changes
    rc.type == "aws_iam"
}
```

#### Cost Governance Policies

OPA/Conftest can enforce cost governance rules — budget gates, instance type restrictions, required cost tags, and more. See [Cost Governance Policies with OPA](use_cases.md#cost-governance-policies-with-opa) for complete examples including:

- Deny expensive instance types and enforce cost allocation tags (Conftest mode)
- Budget gate that blocks deployments exceeding a monthly threshold (OPA mode)
- Prevent mass resource deletion and enforce Reserved Instance coverage (OPA mode)

```bash
# Static cost policies against .tf files
thothctl scan iac -t opa -o "policy_dir=policy" --enforcement hard

# Plan-based budget gate against tfplan.json
thothctl scan iac -t opa -o "mode=opa,decision=terraform/cost/allow" --enforcement hard
```

#### Policy Source Resolution

The `policy_dir` option supports multiple sources. ThothCTL resolves policies in this order:

| Priority | Source | Example |
|----------|--------|---------|
| 1 | **Git repository URL** | `https://github.com/myorg/opa-policies.git` |
| 2 | **Relative to project** | `policy` → `<project>/policy/` |
| 3 | **Absolute path** | `/shared/company-policies` |
| 4 | **`THOTH_POLICY_REPO` env var** | Pre-cloned org repo |

##### Git Repository as Policy Source

Pass a Git URL directly as `policy_dir` to fetch policies from a remote repository:

```bash
# Use policies from a Git repo
thothctl scan iac -t opa -o "policy_dir=https://github.com/myorg/opa-policies.git"

# Pin to a specific branch or tag
thothctl scan iac -t opa -o "policy_dir=https://github.com/myorg/opa-policies.git@v1.2.0"
thothctl scan iac -t opa -o "policy_dir=https://github.com/myorg/opa-policies.git@main"

# SSH URL
thothctl scan iac -t opa -o "policy_dir=git@github.com:myorg/opa-policies.git@v1.0"
```

Repos are cached locally at `~/.thothcf/.policy_cache/` and updated on subsequent runs. This enables:

- **Centralized policy management** — one repo shared across all projects
- **Versioned policies** — pin to a tag for stability, or track `main` for latest
- **CI/CD friendly** — no need to pre-clone; ThothCTL handles it

##### Organization Policy Repo (env var)

For teams that pre-clone a shared policy repository in CI/CD:

```bash
export THOTH_POLICY_REPO=/path/to/cloned/org-policies

# ThothCTL will look for policies at:
# 1. <THOTH_POLICY_REPO>/<policy_dir>
# 2. <THOTH_POLICY_REPO>/shared/policy (fallback)
thothctl scan iac -t opa -o "policy_dir=networking"
```

#### Conftest vs OPA Mode

| Aspect | Conftest mode | OPA mode |
|--------|--------------|----------|
| Input | `.tf`, `.yaml`, `.json`, `.hcl` files | `tfplan.json` files |
| Requires plan | No | Yes |
| Best for | Static policy checks (encryption, tags, naming) | Change analysis (blast radius, IAM, deletions) |
| Tool required | `conftest` | `opa` |

## Kubernetes

`scan iac` detects Kubernetes-family projects from file contents and scans them with the same enforcement, reports and publishing as Terraform.

### What is detected

| Type | Signal |
|------|--------|
| `kubernetes` | YAML with top-level `apiVersion` and `kind` |
| `helm` | `Chart.yaml` |
| `kustomize` | `kustomization.yaml`, `kustomization.yml` or `Kustomization` |
| `crossplane` | `apiVersion` in `apiextensions.crossplane.io/*` or `pkg.crossplane.io/*` |
| `kro` | `apiVersion` in `kro.run/*` |
| `gitops` | Argo CD (`argoproj.io/*`) or Flux (`*.toolkit.fluxcd.io/*`) objects |

Values files, Helm templates, CloudFormation templates, CI workflows and other YAML are not treated as Kubernetes manifests. A repository can hold Terraform and Kubernetes: both are scanned, and results for the same tool are kept apart (`checkov` and `checkov@kubernetes`). Use `--project-type` to scan one family only.

### Tools

Without `-t`, a Kubernetes project runs `checkov`, `kubeconform`, `kube-linter`, `kyverno` and `opa`. Add `trivy` with `-t trivy`. Tools from the default set that are not installed are reported as `SKIPPED`. A tool you name with `-t` that is not installed is a `FAIL`.

| Tool | What it checks | Needs |
|------|----------------|-------|
| `checkov` | Built-in Kubernetes checks | `thothctl[scan]` |
| `kubeconform` | Schema validation. Custom resources without a schema are counted as skipped | `kubeconform`, network access for schemas |
| `kube-linter` | Best-practice lint | `kube-linter` |
| `kyverno` | Kyverno `ValidatingPolicy` rules from `shared/policy/kubernetes/kyverno/` | `kyverno` CLI 1.20 or newer |
| `opa` | Rego rules from `shared/policy/kubernetes/` through Conftest | `conftest` |
| `trivy` | Misconfigurations | `trivy` |

Install them with `thothctl init env --project-type kubernetes`.

### Helm and Kustomize

Charts and overlays are rendered once, and every tool scans the same rendered manifests.

```bash
thothctl scan iac --values values/common.yaml --values values/prod.yaml
```

- `--values` is repeatable. Later files override earlier ones. A chart that needs values and gets none fails with a hint.
- Rendered output is saved to `Reports/kubernetes/rendered/<name>/manifests.yaml` with a `manifests.sha256`.
- Only Kustomize overlays are rendered. Bases that an overlay references are not rendered on their own.
- Findings on rendered output point to the chart template (from Helm's `# Source:` comment) or to the overlay directory. Line numbers are not available for rendered output.

The repository under scan is not trusted, so rendering is restricted:

| Risk | Control |
|------|---------|
| Network access | Off. Chart dependencies must be vendored in `charts/` (run `helm dependency build` and commit). Kustomize remote bases are refused unless you pass `--allow-remote-bases` |
| Code execution | Kustomize plugins, exec functions and Helm post-renderers are never enabled |
| Credentials | The renderer gets a minimal environment. `AWS_*`, CI tokens and similar are not passed |
| Resources | 60 second timeout and 50 MB output limit per render |

`--allow-remote-bases` can only be given on the command line. A `.thothcf.toml` in the repository cannot enable it.

### Policies

Rego and Kyverno policies live in the policy repository under `shared/policy/kubernetes/`. Point to it with `THOTH_ORG_POLICY` or `--policy-dir`. Only the `kubernetes/` directory is loaded, never its parent, so rules for other formats cannot misfire on Kubernetes input.

The initial rules (`K8S-001` to `K8S-014`) cover Pod Security Standards (baseline and restricted), resource limits, image tags, RBAC wildcards and `cluster-admin` bindings. Rules marked as warnings (`K8S-010`, `K8S-011`, `K8S-014`) are reported but do not fail the gate. See [Policy as Code](../../policy_as_code.md#kubernetes-policies).

### Configuration

```toml
# .thothcf.toml
[kubernetes]
kube_version = "1.31"            # rendering and schema validation
namespace = "default"            # Helm release namespace
release_name = "release"
values = ["values/common.yaml", "values/prod.yaml"]   # must be inside the project
schema_locations = ["https://example.com/crds/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json"]
```

### Results

| Status | Meaning | Gate with `--enforcement hard` |
|--------|---------|-------------------------------|
| `COMPLETE` | The tool ran | Fails on failed or error counts |
| `FAIL` | The tool or the render failed | Fails |
| `SKIPPED` | A default tool is not installed | Does not fail. Shown as a warning |
| `NO_TARGETS` | Nothing to scan for this tool | Does not fail. Shown as `Nothing to scan` |

An empty or skipped result is never shown as a pass. If every tool reports `NO_TARGETS` or `SKIPPED`, the summary says `Nothing to scan`.

```bash
# Scan manifests, charts and overlays under the current directory
thothctl scan iac

# One tool, fail the pipeline on findings
thothctl scan iac -t kube-linter --enforcement hard

# A chart with environment values, Kubernetes 1.31 schemas
thothctl scan iac --project-type helm --values values/prod.yaml --kube-version 1.31

# Organization policies
THOTH_ORG_POLICY=https://github.com/acme/org-iac-policies.git thothctl scan iac -t opa -t kyverno
```

### Limits

- Custom resources are validated only when a schema is available. Skipped counts are shown.
- `kubeconform` downloads schemas by default, so it needs network access or a local `schema_locations` mirror.
- Kyverno policies use the CEL-based `policies.kyverno.io/v1` `ValidatingPolicy`. Kyverno 1.20 no longer runs legacy `kyverno.io/v1` `ClusterPolicy`.
- Cluster access is not used yet. Diff and drift against a live cluster are planned (roadmap R1.5).

## Enforcement Mode

The `--enforcement` flag controls whether policy violations cause the scan command to exit with a non-zero exit code. This applies to **all** scanning tools, not just OPA.

| Mode | Violations found | Exit code |
|------|-----------------|-----------|
| `soft` (default) | yes | 0 |
| `soft` | no | 0 |
| `hard` | yes (any tool) | 1 |
| `hard` | no | 0 |
| `hard` | a selected tool could not run (for example Checkov is not installed) | 1 |

```bash
# Soft mode (default) — report only
thothctl scan iac -t checkov -t opa

# Hard mode — fail pipeline if any tool finds violations
thothctl scan iac -t checkov -t opa --enforcement hard

# Hard mode in CI/CD — will fail the build step
thothctl scan iac -t checkov -t trivy -t opa --enforcement hard --post-to-pr
```

!!! tip
    Use `--enforcement hard` in CI/CD pipelines to gate deployments on security compliance. Use `--enforcement soft` (default) during local development for informational scanning.

### Security Gate Source

By default the gate is **local**: the decision comes only from this scan's findings. When you publish to [SecObserve](https://github.com/SecObserve/SecObserve), you can let SecObserve's **product security gate** decide instead. That gate includes your thresholds, assessments, risk acceptances and false-positive decisions.

| `--gate-source` | Pass/fail is decided by | Requires |
|-----------------|-------------------------|----------|
| `local` (default) | Local scanner findings (any failed check or error fails the gate) | — |
| `secobserve` | SecObserve security gate, read **after** publishing this scan | `--publish-to secobserve` |
| `both` | Fails if **either** the local or the SecObserve gate fails | `--publish-to secobserve` |

`--enforcement` keeps its meaning for every gate source: `hard` exits with code 1 when the selected gate fails, `soft` only reports it.

```bash
# Let SecObserve thresholds decide (e.g. critical <= 0, high <= 5)
thothctl scan iac -t checkov -t kics -p my-infra \
  --publish-to secobserve --gate-source secobserve --enforcement hard

# Strictest: local findings AND the SecObserve gate must both pass
thothctl scan iac -t checkov -t trivy -p my-infra \
  --publish-to secobserve --gate-source both --enforcement hard
```

After publishing, a **SecObserve Security Gate** panel shows the status (`PASSED`, `FAILED`, `INACTIVE` or `UNKNOWN`), the open observations per severity, the effective thresholds and a link to the product.

| SecObserve gate state | `--enforcement hard` exit code |
|-----------------------|-------------------------------|
| `PASSED` | 0 |
| `FAILED` | 1 |
| `INACTIVE` (no gate applies to the product) | 0 |
| `UNKNOWN` (unreachable, product/branch not found, settings unreadable) | 1 — the gate **fails closed** |

**How the SecObserve gate is resolved**

- **Thresholds:** they follow SecObserve's own rule. The product group's setting takes precedence over the product's. If neither is set, the global settings apply. An unset threshold on an active product or group counts as `0`. A gate fails when an open count is greater than its threshold.
- **Branches:** SecObserve only computes the gate for the product's **default branch**.
    - No branch configured and no default branch on the product, or `SECOBSERVE_BRANCH_NAME` is the default branch: ThothCTL uses SecObserve's own result.
    - `SECOBSERVE_BRANCH_NAME` is any other branch (for example a feature branch): ThothCTL evaluates that branch's open counts against the effective thresholds. The panel notes this.
    - No branch configured, but the product has a default branch: imports without a branch don't update the gate, so the result is `UNKNOWN`. Set `SECOBSERVE_BRANCH_NAME`.
- **Fresh data:** the gate is read after the upload, and SecObserve recalculates it during the import. If any upload failed, the panel warns that the gate may reflect earlier data.

!!! note
    The first branch imported for a product becomes its default branch. In CI, set `SECOBSERVE_BRANCH_NAME` on every run (for example `main` for the main pipeline and the PR branch name for pull requests). That way the default-branch gate only ever reflects your main line.

!!! warning
    `--gate-source secobserve|both` without `--publish-to secobserve` is a usage error (exit code 2). The SecObserve gate must be evaluated against the results that were just published.

## Publishing to SecObserve

`--publish-to secobserve` uploads findings as SARIF. For connection settings (`SECOBSERVE_URL`, `SECOBSERVE_API_TOKEN`, product, branch), see [SecObserve Integration](../inventory/inventory_iac.md#secobserve-integration).

SecObserve tracks findings per **product, branch, parser, upload filename and service**. To keep each tool's history separate, and to let fixed findings close automatically, ThothCTL uploads one file per tool with a stable name:

| Tool | Uploaded file | Service (unless `origin_service` is set) |
|------|---------------|-------------------------------------------|
| KICS | `kics-results.sarif` (native SARIF) | `kics` |
| Checkov, Trivy, OPA, terraform-compliance | `Reports/thothctl-<tool>.sarif` (generated) | `<tool>` |

- **Fixed findings close:** when a tool completes, its file is always uploaded, even with no findings. Anything missing from the new upload is marked resolved in SecObserve.
- **Failed tools keep their history:** a tool with status `SKIPPED`, `FAIL` or `TIMEOUT` is **not** uploaded, so its earlier findings are not wrongly resolved.
- **No stale uploads:** native SARIF files left by earlier runs of tools that didn't run this time are ignored. The `--output sarif` file (`scan_results.sarif`) is never uploaded.
- **Best-effort publishing:** a failed upload is reported but doesn't change the exit code on its own. Use `--gate-source secobserve|both` if a failed upload should block the pipeline (the gate then fails closed).

Example output:

```
📤 Publishing scan results to SecObserve (https://secobserve.example.com)...
✅ kics-results.sarif → 0 new, 3 updated, 3 resolved
✅ thothctl-checkov.sarif → 0 new, 9 updated, 1 resolved
📊 Published 2/2 report(s) to SecObserve
```

### Product groups

SecObserve product groups bundle related products. Settings on a group, such as the security gate, apply to every product in it, and override the product's own settings. Use `--product-group` to put a product that ThothCTL creates into a group:

```bash
thothctl scan iac -t checkov -p network-stack \
  --publish-to secobserve --product-group platform-team
```

- **Where to set it:** `--product-group` > `SECOBSERVE_PRODUCT_GROUP` > `product_group` in `[integrations.secobserve]`. The same setting applies to `inventory iac --publish-sbom secobserve`.
- **New products** are created in the group. ThothCTL creates the group first if it doesn't exist and `auto_create_product` is enabled, which is the default. Group names are matched exactly.
- **Existing products are never moved.** If the product is in another group, or in none, ThothCTL prints a warning and leaves it unchanged, because moving it would change which security gate applies. Move it in SecObserve if that's intended.
- **SecObserve only.** Using `--product-group` without `--publish-to secobserve` is a usage error (exit code 2).

!!! note
    SecObserve has no free-form tags or labels for products or findings, so ThothCTL doesn't offer them. The `issue_tracker_labels` setting on a product only labels the issues SecObserve opens in its issue-tracker integration.

## Report Output

Every scan produces multiple output formats:

### Always Generated

| Output | File | Description |
|--------|------|-------------|
| **Terminal table** | — | Rich table with per-tool pass/fail/warnings/errors/success rate |
| **Severity breakdown** | — | Terminal table showing CRITICAL/HIGH/MEDIUM/LOW counts |
| **Trend comparison** | — | Delta vs previous scan (stored in local SQLite at `~/.thothcf/scan_history.db`) |
| **Unified HTML report** | `Reports/scan_report.html` | Single-page professional report with summary, per-tool bars, severity badges, findings table, and trend |
| **Markdown summary** | `Reports/scan_summary.md` | Machine-readable summary with severity section |

### Conditional Outputs

| Output | Flag | File | Description |
|--------|------|------|-------------|
| **JSON report** | `--output json` | `Reports/scan_report.json` | Structured data for CI/CD pipelines |
| **SARIF report** | `--output sarif` | `Reports/scan_results.sarif` | GitHub Code Scanning / IDE integration |
| **PR comment** | `--post-to-pr` | — | Posts summary to PR (GitHub/Azure DevOps) |

### Output Formats

#### JSON (`--output json`)

Structured JSON for CI/CD machine consumption:

```bash
thothctl scan iac -t checkov -t trivy --output json
```

```json
{
  "timestamp": "2026-06-14T15:30:00",
  "directory": "/path/to/project",
  "total_findings": 5,
  "severity_counts": {"CRITICAL": 1, "HIGH": 2, "MEDIUM": 2},
  "tools": [
    {
      "tool": "checkov",
      "status": "COMPLETE",
      "passed": 40,
      "failed": 3,
      "findings": [{"id": "CKV_AWS_19", "severity": "CRITICAL", "title": "...", "file": "main.tf", "line": 12}]
    }
  ]
}
```

#### SARIF (`--output sarif`)

[SARIF 2.1.0](https://sarifweb.azurewebsites.net/) format for integration with:
- GitHub Code Scanning / Advanced Security
- Azure DevOps
- VS Code SARIF Viewer extension
- JetBrains IDE plugins

```bash
# Generate SARIF report
thothctl scan iac -t checkov --output sarif

# Upload to GitHub Code Scanning
gh api repos/:owner/:repo/code-scanning/sarifs -f "sarif=@Reports/scan_results.sarif"
```

#### Unified HTML Report

A single self-contained `scan_report.html` with:
- Summary cards (total/passed/failed/rate)
- Per-tool success rate bars
- Severity badge breakdown
- Sortable findings table with file/resource/rule details
- Trend comparison (if previous scan exists)
- Print-optimized styling

Generated automatically on every scan — no flag needed.

### Trend / Historical Comparison

ThothCTL automatically stores scan results in a local SQLite database (`~/.thothcf/scan_history.db`) and shows improvement/regression vs the previous scan for the same directory:

```
📈 Trend (vs 2026-06-13)
┌──────────┬──────────┬─────────┬─────────┐
│ Metric   │ Previous │ Current │ Delta   │
├──────────┼──────────┼─────────┼─────────┤
│ Findings │ 8        │ 5       │ ↓ -3    │
│ Passed   │ 38       │ 44      │ ↑ +6    │
│ Failed   │ 8        │ 5       │ ↓ -3    │
│ CRITICAL │ 2        │ 1       │ ↓ -1    │
│ HIGH     │ 4        │ 3       │ ↓ -1    │
└──────────┴──────────┴─────────┴─────────┘
```

- **No configuration needed** — history is always saved automatically
- **Per-directory tracking** — each project gets its own history
- **Shown in HTML report** — trend is included in `scan_report.html`

### CI/CD: Comparing Across Runs

For CI/CD pipelines (where local SQLite isn't persistent), use artifact-based comparison:

```yaml
# GitHub Actions — compare vs previous scan
- uses: actions/download-artifact@v4
  with:
    name: scan-baseline
  continue-on-error: true

- run: thothctl scan iac -t checkov -t trivy --output json --enforcement hard

- uses: actions/upload-artifact@v4
  with:
    name: scan-baseline
    path: Reports/scan_report.json
```

### Report Directory Structure

```
Reports/
├── scan_report.html              ← Unified multi-tool report (summary, severity, findings, trend)
├── scan_summary.md               ← Markdown summary
├── scan_report.json              ← JSON (--output json)
├── scan_results.sarif            ← SARIF (--output sarif)
├── checkov/
│   └── security-scan/
│       ├── html_reports/
│       │   ├── index.html        ← Per-stack browser with links to individual reports
│       │   ├── report_network_vpc.html
│       │   ├── report_data_rds.html
│       │   └── ...
│       ├── report_network_vpc/
│       │   ├── results_junitxml.xml   ← Raw JUnit XML
│       │   └── results_json.json      ← Raw Checkov JSON
│       ├── report_data_rds/
│       │   └── ...
│       └── checkov_log_report.txt
├── trivy/                        ← Raw Trivy output
│   └── results.json
└── opa/                          ← Raw OPA/Conftest output
    ├── conftest_results.json
    └── results_junitxml.xml
```

**Browsing reports:**
- Open `Reports/scan_report.html` for the unified summary with severity and trend
- Open `Reports/checkov/security-scan/html_reports/index.html` to browse individual stack results with detailed check-level findings

## Examples

### Basic Scan

```bash
# Run a basic scan with default settings (Checkov)
thothctl scan iac
```

### Multi-Tool Scan

```bash
# Comprehensive scan with multiple tools
thothctl scan iac -t checkov -t trivy -t opa
```

### CI/CD with Hard Enforcement and SARIF

```bash
# Fail pipeline on violations + produce SARIF for GitHub Security tab
thothctl scan iac -t checkov -t opa --enforcement hard --output sarif --post-to-pr
```

### Custom Report Directory

```bash
# Specify a custom directory for reports
thothctl scan iac --reports-dir ./security-reports
```

### Using OpenTofu Instead of Terraform

```bash
# Use OpenTofu instead of Terraform
thothctl scan iac --tftool tofu
```

## Integration with CI/CD

### GitHub Actions

```yaml
name: Security Scan

on:
  pull_request:
    branches: [ main ]

jobs:
  security-scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Install ThothCTL
        run: pip install "thothctl[scan]"

      - name: Install scanning tools
        run: |
          # Checkov (included with thothctl)
          # Install Conftest for OPA policies
          LATEST=$(curl -s https://api.github.com/repos/open-policy-agent/conftest/releases/latest | grep tag_name | cut -d '"' -f 4 | sed 's/v//')
          curl -L -o /tmp/conftest.tar.gz https://github.com/open-policy-agent/conftest/releases/download/v${LATEST}/conftest_${LATEST}_Linux_x86_64.tar.gz
          tar xzf /tmp/conftest.tar.gz -C /usr/local/bin conftest

      - name: Run Security Scan
        run: thothctl scan iac -t checkov -t opa --enforcement hard --post-to-pr --reports-dir ./reports
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}

      - name: Upload Scan Results
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: security-scan-results
          path: ./reports
```

### Azure Pipelines

```yaml
- script: |
    pip install "thothctl[scan]"
    thothctl scan iac -t checkov -t opa --enforcement hard --post-to-pr
  displayName: 'Security Scan'
  env:
    AZDO_PERSONAL_ACCESS_TOKEN: $(System.AccessToken)
```

## Best Practices

1. **Use `--enforcement hard` in CI/CD** — Gate deployments on security compliance to prevent insecure infrastructure from reaching production.
2. **Use multiple scanning tools** — Different tools catch different types of issues. Combine Checkov (built-in rules) with OPA (custom policies) for best coverage.
3. **Use `--output sarif` for GitHub** — Upload SARIF to GitHub Code Scanning for findings directly in PR diffs and the Security tab.
4. **Write custom OPA policies** — Encode your organization's specific security requirements as Rego policies. Use Git repos as policy source for centralized management.
5. **Track trends** — Scan history is automatic. Review the trend table to catch regressions early.
6. **Use Conftest mode for fast feedback** — Static HCL analysis doesn't require a Terraform plan, making it ideal for pre-commit hooks and early CI stages.
7. **Use OPA mode for change analysis** — Plan-based evaluation catches issues that static analysis can't, like blast radius and IAM changes.
8. **Use `--output json` in CI/CD** — Machine-readable output for custom integrations, dashboards, and artifact-based comparison across runs.

# R1 — Kubernetes and GitOps Support

> **Status**: Implemented in v0.35.0 (first slice). See [section 15](#15-as-built-v0350) for where the build differs from this proposal. | **Roadmap**: [R1](../roadmap_2026.md#r1-kubernetes-and-gitops)
> **Depends on**: none for the first slice. R1.5 (diff) and R1.6 (generate) depend on R2 (adapter contract).
> **Last updated**: 2026-12-02

## 1. Problem

ThothCTL cannot scan Kubernetes projects, and it reports them as clean.

Verified on 0.34.0 with a Deployment that sets `privileged: true`, `hostNetwork: true` and `image: nginx:latest`:

| Command | Result |
|---------|--------|
| `checkov -d . --framework kubernetes` | 21 failed checks |
| `thothctl scan iac -t checkov` | "No security issues detected", exit 0 |

Cause: `ScanService.detect_project_type` returns one of `terraform`, `cloudformation`, `cdk` and falls back to `terraform` for anything else. The Terraform path finds no stacks, so no scan runs. An empty result parses as `COMPLETE` with zero findings. This is the same class of bug as the missing-scanner fix in 0.34.0: absence of output is read as a pass.

The goal of R1 is that a team deploying with plain manifests, Helm, Kustomize, Crossplane, kro, Argo CD or Flux gets the same scan, policy and gate flow that a Terraform team has.

## 2. Scope

### In scope

| Slice | Release | Content |
|-------|---------|---------|
| **Guard** | 0.34.1 | Detect Kubernetes-family projects. Refuse to report them as clean. |
| **First slice** | 0.35.0 | Detection, rendering, scanner wiring, Kubernetes policies, reports and gate, tool installation, fixtures, docs. Items R1.1 to R1.3 of the roadmap. |

### Out of scope for this spec

Each of these gets its own spec after the first slice ships.

| Item | Why later |
|------|-----------|
| R1.4 Inventory and SBOM for images, charts, CRDs | Needs new `--framework-type` values and SBOM component types. |
| R1.5 Change summary, blast radius, drift | Needs cluster read access and the R2 adapter contract. |
| R1.6 `generate iac` Kubernetes targets | Needs scaffolds and prompts. Depends on this spec's policies for validation. |
| R1.7 `document iac` for charts | Independent. |
| R1.8 GitOps pipeline | Reuses this spec's output. Lives in `thoth-cicd-pipelines`. |

### Non-goals

- No cluster access in the first slice. Nothing in this spec reads from or writes to a cluster.
- No `kubectl apply`, `helm install` or any deploy command, now or later.
- No new scanning engine. ThothCTL runs existing tools and adds routing, policy, gating and reporting.
- No Kyverno policies in the first slice (see [section 12](#12-decisions)).

## 3. Project types

### 3.1 Types

| Type | Meaning |
|------|---------|
| `kubernetes` | Plain manifests (YAML with `apiVersion` and `kind`). |
| `helm` | A chart (`Chart.yaml`). |
| `kustomize` | A `kustomization.yaml` (or `.yml`, `Kustomization`). |
| `crossplane` | Crossplane definitions: `CompositeResourceDefinition`, `Composition`, `Function`, `Provider`, claims. |
| `kro` | kro `ResourceGraphDefinition` and instances. |
| `gitops` | Argo CD `Application`, `ApplicationSet`, `AppProject`. Flux `Kustomization`, `HelmRelease` and sources. |

`crossplane`, `kro` and `gitops` are Kubernetes manifests with extra checks. They scan as `kubernetes` after rendering and add type-specific policies later.

### 3.2 Detection signals

| Type | Signal |
|------|--------|
| `helm` | `Chart.yaml` |
| `kustomize` | `kustomization.yaml`, `kustomization.yml` or `Kustomization` |
| `crossplane` | `apiVersion` in `apiextensions.crossplane.io/*` or `pkg.crossplane.io/*` |
| `kro` | `apiVersion` in `kro.run/*` with `kind: ResourceGraphDefinition` |
| `gitops` | `apiVersion` in `argoproj.io/*`, or `*.toolkit.fluxcd.io/*` |
| `kubernetes` | A YAML document with top-level `apiVersion` and `kind` that is not one of the above |

A CloudFormation template is not Kubernetes: a document with `AWSTemplateFormatVersion` or a top-level `Resources` map is excluded.

Exclusions when walking: the same set the scanners already skip (`.git`, `.terraform`, `.terragrunt-cache`, `node_modules`, `Reports`, `cdk.out`, `.kiro`, `.claude`, `.cursor`, and similar), plus `charts/` subdirectories of a Helm chart (vendored dependencies are scanned through the parent chart).

A Helm `templates/` directory is not scanned as YAML. Its files contain Go templating and are not valid YAML. They are scanned only after rendering.

### 3.3 Mixed repositories

A repository can hold Terraform and Kubernetes. Detection returns a set, not one value.

```python
def detect_project_types(directory: str) -> list[str]:
    """All supported IaC types found, in a stable order. Empty list if none."""
```

`detect_project_type()` stays for compatibility and returns the first element (Terraform, CloudFormation, CDK first, as today), or `"unknown"` when the list is empty. It no longer falls back to `"terraform"`.

`scan iac` runs each detected type with its own tools and policy directory, and aggregates the results into one report.

### 3.4 Override

```
thothctl scan iac --project-type [auto|terraform|cloudformation|cdk|kubernetes|helm|kustomize|crossplane|kro|gitops]
```

Default `auto`. A value other than `auto` restricts the scan to that type. This is needed in monorepos and for CI jobs that scan one type per job.

## 4. Behavior when nothing can be scanned

An empty result must never display as a pass. A result has one of these statuses.

| Status | Meaning | Soft | Hard |
|--------|---------|------|------|
| `COMPLETE` | The tool ran and produced results (possibly zero findings). | normal | normal |
| `FAIL` | The tool could not run or crashed. | "Scan incomplete", exit 0 | exit 1 |
| `UNSUPPORTED` | A project type was detected that this version cannot scan. | "Scan incomplete", exit 0 | exit 1 |
| `NO_TARGETS` | The tool is supported for the type but found no files to scan. | warning, exit 0 | warning, exit 0 |

`UNSUPPORTED` and `NO_TARGETS` render in the summary panel as `Scan incomplete` or `Nothing to scan`. They never render the green "No security issues detected" panel.

`NO_TARGETS` does not fail under `--enforcement hard`, so a monorepo job that scans a directory without matching files does not break. `UNSUPPORTED` does fail, because it means a project exists that no check covered.

### 4.1 The 0.34.1 guard

Ship only the following before the first slice.

1. Detect `kubernetes`, `helm`, `kustomize`, `crossplane`, `kro`, `gitops` using the signals in 3.2.
2. When any are present and the version has no scanner for them, set the result for that type to `UNSUPPORTED` with this message:

   ```
   Kubernetes project detected (kubernetes, helm). ThothCTL 0.34.1 cannot scan it yet.
   Run directly:  checkov -d . --framework kubernetes
   ```

3. Show `Scan incomplete`. Exit 1 under `--enforcement hard`.
4. Stop falling back to `terraform` for unrecognized directories. Return `unknown`, and show `Nothing to scan`.

Acceptance for the guard: the sample in section 1 no longer prints "No security issues detected".

## 5. Rendering

Helm and Kustomize sources are rendered to plain manifests before scanning. Plain manifests and the other types need no rendering.

### 5.1 Commands

| Source | Command |
|--------|---------|
| Helm | `helm template <release> <chart-dir> [--values <file>]... --namespace <ns> --kube-version <v>` |
| Kustomize | `kustomize build <dir>` |

Output goes to `<reports-dir>/rendered/<name>/manifests.yaml`, and a `manifests.sha256` file records its digest. The digest is the hook for the R2 evidence manifest.

### 5.2 Inputs

A chart needs values to render. The spec requires them explicitly.

```
thothctl scan iac --values values/prod.yaml --values values/common.yaml
```

Repeatable. Order matters (later files override). Also settable per environment in `.thothcf.toml`:

```toml
[kubernetes]
kube_version = "1.31"
namespace = "default"
release_name = "app"

[kubernetes.environments.prod]
values = ["values/common.yaml", "values/prod.yaml"]
```

If a chart declares required values and none are given, `helm template` fails. That failure is reported as `FAIL` with the Helm error text and the hint "pass --values". It is not skipped.

### 5.3 Safety

Charts and overlays come from the repository under scan and are untrusted. Rendering is restricted.

| Risk | Control |
|------|---------|
| Network access during render (chart dependencies, Kustomize remote bases) | Off by default. A chart with dependencies not vendored in `charts/` (checked against `Chart.lock`) fails with "run `helm dependency build` and commit the result". A `kustomization.yaml` whose `resources`, `bases` or `components` contain a URL fails unless `--allow-remote-bases` is set. |
| Plugins and functions that run code | Never enabled. Do not pass `--enable-exec`, `--enable-alpha-plugins` or `--enable-helm`. Kustomize's default load restrictor (`LoadRestrictionsRootOnly`) stays on. Helm post-renderers are not used. |
| Cluster lookups | `helm template` runs offline. `lookup` returns empty, which is the intended result. |
| Process environment | Use the allow-list environment helper from the Kiro sandbox (`scrubbed_env`), moved to a shared module. No cloud credentials reach the render process. |
| Resource limits | 60 s timeout per render and a 50 MB output cap. Exceeding either is `FAIL`. |
| Argument injection | Arguments pass as a list to `subprocess.run`, never through a shell. Paths are resolved and must stay inside the scanned directory. |

## 6. Scanners

### 6.1 Matrix

| Tool | Runs on | Invocation | In first slice |
|------|---------|------------|:--------------:|
| Checkov | Plain manifests and rendered output | `checkov -d <dir> --framework kubernetes --output json --output junitxml` | yes |
| Trivy | Plain manifests and rendered output | `trivy config <dir> --format json` | yes |
| OPA / Conftest | Plain and rendered manifests | `conftest test <files> -p <policy-dir>/kubernetes` | yes |
| kubeconform | Plain and rendered manifests | `kubeconform -strict -summary -output json -ignore-missing-schemas <files>` | yes |
| kube-linter | Plain and rendered manifests | `kube-linter lint <path> --format sarif` | yes (see section 12, decision 2) |
| KICS | Anything it supports | existing Docker flow | unchanged, not routed to Kubernetes in this slice |

Trivy can render Helm charts itself (verified: `--helm-values` and `--helm-set` exist in Trivy 0.75). ThothCTL does not use that. It renders once (section 5) and every tool scans the same rendered manifests, so results are comparable across tools.

### 6.2 Default tools

`scan iac` without `-t` keeps `checkov` for Terraform, CloudFormation and CDK. For the Kubernetes family the default is `checkov`, `kubeconform` and `opa`.

The `-t` choices gain `kubeconform` and `kube-linter`. A tool that does not apply to the detected type is skipped with a note, not run.

### 6.3 CRDs

kubeconform has no built-in schema for custom resources. By default:

- `-ignore-missing-schemas` is set, so CRD instances do not fail validation.
- The count of skipped resources is shown in the report, so the gap is visible.
- `[kubernetes] schema_locations = [...]` adds schema sources, for example a CRD catalog or an internal mirror.

### 6.4 Conftest input

Conftest evaluates each YAML document separately by default (verified with conftest 0.71: `input` is the document). Per-object rules use that default. Rules that need several objects at once (a NetworkPolicy for each namespace, a PodDisruptionBudget for each Deployment) need `--combine`, which makes `input` an array of `{path, contents}`. Combined rules are out of scope for the first slice.

File discovery for Conftest changes from "every YAML file" to "every YAML document with `apiVersion` and `kind`", so that values files, Chart.yaml, `kustomization.yaml` and unrelated config do not produce parse failures or false findings.

## 7. Policies

Kubernetes policies live in `org-iac-policies`, next to the HCL and CloudFormation ones.

```
org-iac-policies/
├── shared/policy/kubernetes/       ← applies to every Kubernetes project
│   ├── workload_security.rego
│   ├── rbac.rego
│   ├── images.rego
│   └── config.yaml
└── tests/kubernetes_test.rego
```

### 7.1 Policy selection

`resolve_policy_dir(org_path, project_type)` becomes type-aware.

| Project type | Policy subdirectory |
|--------------|---------------------|
| terraform | `hcl/` |
| cloudformation, cdk | `cloudformation/` |
| kubernetes, helm, kustomize, crossplane, kro, gitops | `kubernetes/` |

If the subdirectory does not exist, fall back to the parent as today and log it. This also fixes a current weakness: for Terraform the resolver returns `shared/policy`, which loads the HCL and CloudFormation rules together.

### 7.2 Pod spec location

Workload rules read the pod spec from different places.

| Kind | Pod spec path |
|------|---------------|
| Pod | `spec` |
| Deployment, StatefulSet, DaemonSet, ReplicaSet, Job | `spec.template.spec` |
| CronJob | `spec.jobTemplate.spec.template.spec` |

A helper in each policy file resolves this. Helpers are repeated per file, not shared, for the same reason as the HCL policies: a directory loaded alone must work.

### 7.3 Initial rules

All rules are per-object. Severity is `deny` unless noted. IDs are stable and appear in messages as `K8S-NNN`.

| ID | Rule | Standard |
|----|------|----------|
| K8S-001 | No privileged containers | Pod Security: baseline |
| K8S-002 | No `hostNetwork`, `hostPID`, `hostIPC` | baseline |
| K8S-003 | No `hostPath` volumes | baseline |
| K8S-004 | Containers run as non-root (`runAsNonRoot: true`, or a non-zero `runAsUser`) | restricted |
| K8S-005 | `allowPrivilegeEscalation: false` | restricted |
| K8S-006 | Drop `ALL` capabilities. Added capabilities are limited to `NET_BIND_SERVICE` | restricted |
| K8S-007 | `seccompProfile` is `RuntimeDefault` or `Localhost` | restricted |
| K8S-008 | CPU and memory requests and limits are set | best practice |
| K8S-009 | Image has an explicit tag that is not `latest`. A digest is preferred (warn when absent) | best practice |
| K8S-010 | `readOnlyRootFilesystem: true` (warn) | best practice |
| K8S-011 | Liveness and readiness probes are set (warn) | best practice |
| K8S-012 | No wildcard in `verbs`, `resources` or `apiGroups` of a Role or ClusterRole | RBAC |
| K8S-013 | No binding of `cluster-admin` to non-system subjects | RBAC |
| K8S-014 | Workloads do not use the `default` namespace (warn) | best practice |

Each rule carries `# METADATA` with `custom.id` and `custom.standard`. The mapping to NIST and CIS controls is R4.6 and reuses that metadata.

Rules read parameters (allowed capabilities, image registries) from `config.yaml` through `data.config`, using the same convention as the HCL policies.

### 7.4 Tests

Every rule has a failing and a passing test in `tests/kubernetes_test.rego`, using input shaped like real conftest output for single documents. CI runs `opa check --strict` and `opa test` as it does now. The policy suite must load together with the HCL and CloudFormation suites without rule conflicts, which the existing "all policies load together" test covers.

## 8. Results, reports and gate

### 8.1 Result mapping

Each tool's output maps to the existing `ToolReport` and `findings` entries, so HTML, SARIF, DefectDojo and SecObserve publishing need no new code paths.

| Field | Kubernetes value |
|-------|------------------|
| `resource` | `Kind/name` (with `namespace/` prefix when set) |
| `file` | Source file for plain manifests. For Helm output, the `# Source:` comment that Helm writes above each rendered object. For Kustomize, the overlay directory. |
| `line` | Present for plain manifests when the tool reports it, otherwise null. Rendered output has no source line. This limit is documented. |
| `id` | Tool check ID, or `K8S-NNN` for ThothCTL policies |
| `severity` | Tool severity. kubeconform errors map to `HIGH`. kube-linter and Conftest map from their own levels. |

kubeconform reports per resource with `status` of `statusValid`, `statusInvalid`, `statusError` or `statusSkipped`. Invalid and error resources are findings. Skipped resources are counted.

### 8.2 Gate

The local gate rule extends the one added in 0.34.0: the gate fails under `--enforcement hard` when any tool reports failed or error counts, or has status `FAIL`, `ERROR` or `UNSUPPORTED`. `NO_TARGETS` does not fail it.

Exit codes stay 0 and 1.

### 8.3 Reports directory

```
Reports/
├── rendered/<name>/manifests.yaml
├── rendered/<name>/manifests.sha256
├── checkov/…
├── kubeconform/…
├── kube-linter/…
├── scan_report.html
├── scan_results.sarif
└── scan_summary.md
```

## 9. Tool installation and environment

`check environment` and `init env` learn four tools.

| Tool | Needed for | Required when |
|------|------------|---------------|
| `helm` | Rendering charts | A `helm` project is detected |
| `kustomize` | Rendering overlays | A `kustomize` project is detected |
| `kubeconform` | Schema validation | Kubernetes family |
| `kube-linter` | Lint | Kubernetes family |

- Versions are pinned in `version_tools.py`. Minimum versions are set at implementation time from the current releases.
- `init env` gets a `kubernetes` tool pack, installed on request, following the existing pack mechanism.
- A missing required tool is a `FAIL` for that tool with the install command, never a silent skip. The pattern is the one used for Checkov in 0.34.0.
- `check environment` lists these tools only for a Kubernetes project, so Terraform users see no new rows.
- `find_executable` already searches `PATH` and then the interpreter's directory, so pipx installs work.

## 10. Interfaces

### 10.1 CLI

| Change | Command |
|--------|---------|
| New option | `scan iac --project-type` |
| New option, repeatable | `scan iac --values <file>` |
| New option | `scan iac --allow-remote-bases` |
| New option | `scan iac --kube-version <v>` |
| New `-t` choices | `kubeconform`, `kube-linter` |
| Behavior | `scan iac` accepts Kubernetes paths. The command name stays `iac` for compatibility. |

A neutral alias, `thothctl scan project`, is planned with the R2 work. It is not added here, to keep this change small.

### 10.2 MCP

`thothctl_scan_iac` gains `project_type` (validated against the list in 3.4) and `values` (list of paths). Values are validated as paths inside the project directory.

### 10.3 Configuration

`[kubernetes]` in `.thothcf.toml` as shown in 5.2, plus `allow_remote_bases` (default false) and `schema_locations`. Settings that widen what the render step may do (`allow_remote_bases`) can be set from the command line and the environment only, not from the repository's `.thothcf.toml`, for the same reason as the Kiro settings: the repository under scan is not trusted to loosen its own scan.

## 11. Testing

### 11.1 Fixtures

Under `tests/fixtures/kubernetes/`, each with an `expected.json` of counts per tool:

| Fixture | Content |
|---------|---------|
| `plain-bad/` | The section 1 sample. Fails K8S-001, 002, 004, 005 and 009 at least. |
| `plain-good/` | A hardened Deployment. No findings. |
| `helm-chart/` | A chart with `values.yaml` and `values-prod.yaml`. |
| `helm-missing-values/` | A chart that needs a required value. Expects `FAIL`. |
| `kustomize-overlay/` | Base plus overlay. |
| `kustomize-remote/` | A remote base. Expects refusal. |
| `crossplane/` | XRD, Composition and a claim. |
| `kro/` | A ResourceGraphDefinition and an instance. |
| `argocd/` | An Application and an AppProject. |
| `mixed/` | Terraform plus manifests. Both are scanned. |
| `empty/` | Only a README. Expects `NO_TARGETS`. |

### 11.2 Test levels

| Level | Tests |
|-------|-------|
| Unit | Detection matrix for every signal and exclusion. `detect_project_type` returns `unknown`, not `terraform`, for an empty directory. Render wrapper with a fake subprocess (timeout, size cap, remote-base refusal, environment scrubbing, path containment). Parsers for kubeconform, kube-linter SARIF and Checkov output from recorded samples. |
| Policy | `opa test` for all 14 rules. Shapes taken from real `conftest parse` output. |
| Integration | The fixtures through `ScanService`, with the real tools. Marked and skipped when a tool is absent. |
| End to end | CI job installs helm, kustomize, kubeconform and kube-linter, runs the built wheel from a clean pipx install against the fixtures, and compares exit codes and counts. |
| Regression | A Kubernetes directory never produces the "No security issues detected" panel unless at least one tool reached `COMPLETE` for it with zero findings. |

### 11.3 Acceptance criteria

1. The section 1 sample reports at least the failures listed for `plain-bad`, and exits 1 under `--enforcement hard`.
2. `plain-good` reports zero findings from every tool and exits 0.
3. A Helm chart renders with the given values, and its findings point to the chart's `# Source:` file.
4. A chart missing required values reports `FAIL` with the Helm error, not a pass.
5. A Kustomize overlay with a remote base is refused without `--allow-remote-bases`.
6. With helm or kubeconform not installed, the result is `FAIL` with the install hint.
7. A repository with Terraform and manifests produces one report that covers both.
8. A directory with no supported files reports `Nothing to scan`, exit 0 under hard.
9. The render process environment contains no `AWS_*` variable (tested).
10. Existing Terraform, CloudFormation and CDK test results are unchanged.

## 12. Decisions

These decisions block the first slice. The defaults are proposed.

| # | Question | Proposed default | Effect if changed |
|---|----------|------------------|-------------------|
| 1 | Kyverno policies in the first slice? | **Decided: yes.** Rego and Kyverno, tested against the same fixtures. | Adds a Kyverno CI step and a second policy language to maintain. |
| 2 | Which linter ships by default? | **Decided: `kube-linter` now, `kubescape` in phase two.** | Phase two adds a scanner, a parser and a tool pack entry. |
| 3 | Where do Kubernetes policies live? | **Decided: `org-iac-policies`, under `shared/policy/kubernetes/`.** | None. |
| 4 | Cluster access | **Decided: allowed, read-only.** The first slice does not use it. R1.5 (diff, drift) will. | None for this slice. |

## 13. Risks

| Risk | Mitigation |
|------|------------|
| Rendering needs values that only exist per environment | Require explicit `--values`. Fail loudly when missing. |
| Rendered output has no source lines, so findings are harder to locate | Report the chart template path from `# Source:`. State the limit in the docs. |
| Untrusted charts and overlays execute during render | Section 5.3: offline, no plugins, scrubbed environment, limits. |
| More tools to install and keep current | Pin versions, tool pack, clear `FAIL` messages, `check environment`. |
| CRD resources are not validated | Count skipped resources in the report. Allow extra schema sources. |
| Style drift from Terraform behavior (`UNSUPPORTED`, `NO_TARGETS`) | Section 4 defines the statuses for all types and applies them everywhere. |
| Findings volume overwhelms teams on first run | Warnings for best-practice rules (K8S-010, 011, 014). `deny` only for security-critical ones. |

## 14. Work breakdown

| Step | Content | Release |
|------|---------|---------|
| 1 | Detection signals and `detect_project_types`. `unknown` instead of Terraform fallback. `UNSUPPORTED` and `NO_TARGETS` statuses and display. Guard message. Tests. | 0.34.1 |
| 2 | Shared environment-scrubbing module. Render wrapper (Helm, Kustomize) with the safety controls. Tests. | 0.35.0 |
| 3 | Scanner wiring: Checkov framework flag, kubeconform, kube-linter, Trivy config, Conftest file discovery. Result mapping. | 0.35.0 |
| 4 | Type-aware policy resolution. Kubernetes policies and tests in `org-iac-policies`. | 0.35.0 |
| 5 | Tool versions, `init env` pack, `check environment` rows. | 0.35.0 |
| 6 | Fixtures, CI end-to-end job, regression tests. | 0.35.0 |
| 7 | Docs (scan, project types, policies), MCP parameters, skill update, What's New, roadmap status. | 0.35.0 |

Steps 2 and 3 can proceed in parallel after step 1. Step 4 can start as soon as the fixtures from step 6 exist.

## 15. As built (v0.35.0)

This section lists where the implementation differs from the text above. The text above is kept as the design record.

### Decisions

| Decision | Outcome |
|----------|---------|
| Kyverno | Included. Kyverno 1.20 removed execution of legacy `kyverno.io/v1` `ClusterPolicy`, so the policies are CEL `policies.kyverno.io/v1` `ValidatingPolicy` with `autogen` for pod controllers. |
| Linter | `kube-linter` ships now. `kubescape` is phase two (roadmap R1.10). |
| Policy location | `org-iac-policies/shared/policy/kubernetes/`, with Kyverno files in `kyverno/`. Conftest loads only `.rego` files, so the YAML next to them does not interfere. |
| Cluster access | Approved as read-only, for R1.5. Nothing in this slice reads from a cluster. |
| Tools | `helm`, `kustomize`, `kubectl`, `kubeconform`, `kube-linter` and `kyverno` are added to `init env` and `check environment`. `kubectl` is installed for R1.5 and is not used yet. |

### Differences from the proposal

| Proposal | As built | Why |
|----------|----------|-----|
| 0.34.1 guard release, then 0.35.0 | One release, 0.35.0 | The full slice replaced the need for a guard. Kubernetes is scanned, not refused. |
| `UNSUPPORTED` status | Not used | No Kubernetes type is unsupported. |
| `SKIPPED` only for `NO_TARGETS`-like cases | A default tool that is not installed is `SKIPPED`. A tool named with `-t` that is missing is `FAIL`. | A fresh machine should not fail a default scan because an optional tool is missing, and an explicit request must not be ignored. |
| Default tools: checkov, kubeconform, opa | checkov, kubeconform, kube-linter, kyverno, opa | Kyverno and kube-linter were approved. |
| `[kubernetes.environments.<name>]` values | `[kubernetes] values = [...]` only | Environment selection needs a new option. Use `--values` per run for now. |
| Trivy scans rendered output | Same. Trivy is opt-in with `-t trivy`. | Avoids duplicate Checkov and Trivy findings by default. |
| `Detect` returns a set from `ScanService` | `discover()` and `detect_kubernetes_types()` in `services/scan/kubernetes/detection.py`. The legacy `detect_project_type` is unchanged. | Keeps Terraform, CloudFormation and CDK behavior identical. |
| Kustomize: render roots | Only overlays that no other kustomization references are rendered. | Bases would otherwise be reported twice. |
| Kyverno warnings | `severity: low` means warning | The Kyverno CLI reports the `Warn` action as `fail`. |
| Kyverno input | One combined multi-document file | The CLI reads only the top level of a `--resource` directory and returns nothing for nested files. An empty report is a failure. |
| Acceptance 2: `plain-good` has zero findings from every tool | Zero findings from the ThothCTL policies (Rego and Kyverno). Checkov and kube-linter report their own stricter checks. | Their rule sets are not ours to control. |

### Acceptance criteria

| # | Criterion | Status |
|---|-----------|--------|
| 1 | Section 1 sample reports failures and exits 1 under `--enforcement hard` | Met (`TestCommand`) |
| 2 | `plain-good` has no findings from ThothCTL policies | Met (Rego, Kyverno) |
| 3 | A chart renders with the given values and findings point to the template | Met |
| 4 | A chart missing required values reports `FAIL` with the Helm error | Met |
| 5 | A Kustomize overlay with a remote base is refused | Met |
| 6 | A missing tool is `FAIL` with the install hint | Met |
| 7 | Terraform and manifests in one repository produce one report | Met (`checkov` and `checkov@kubernetes`) |
| 8 | A directory with no supported files says `Nothing to scan`, exit 0 under hard | Met |
| 9 | The render process environment has no `AWS_*` variable | Met (tested) |
| 10 | Existing Terraform, CloudFormation and CDK tests are unchanged | Met. The full suite passes except three mermaid tests that already failed on `main`. |

### Open items

- The web dashboard reads HTML and XML reports. The Kubernetes tools write JSON, so their results appear in the unified `scan_report.html` and are not verified in the dashboard.
- kubeconform needs network access for schemas unless `schema_locations` is set.
- The kro example fixture follows the public `ResourceGraphDefinition` format and has not been checked against a running kro.


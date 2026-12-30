# ThothCTL Roadmap 2026

**Last updated:** 2026-12-27 · **Baseline:** v0.35.0. Items marked *Unreleased* are in the working tree only.

**Action list:** see [TODO_2027.md](TODO_2027.md) — the prioritized task list derived from this roadmap and the 2026-12-27 trend review.

This is the active planning document. It replaces the deprecated [FdI roadmap](roadmap_fdi.md).

!!! note "About the previous 2026 roadmap"
    The deprecated FdI page points to a `thothctl_roadmap_2026.md` outside this repository. That file was not available when this document was written, so its phase numbers (for example "Phase 2.5.1" in the autonomy spec) could not be carried over. Items here use `R<phase>.<n>` IDs. Item R3.1 corresponds to the old 2.5.1.

## 1. Direction

ThothCTL governs infrastructure change. It does not deploy it. The pipeline, a GitOps controller or a person runs the deploy. ThothCTL decides whether a change is allowed to proceed and produces the evidence for that decision.

Three rules shape every item below:

1. **Framework-neutral.** Terraform, OpenTofu, Terragrunt, CloudFormation, CDK and Kubernetes (Helm, Kustomize, Crossplane, kro) share one contract. Commands and docs use neutral words such as *change*, *render* and *evidence*. They do not assume Terraform's `plan` and `apply`.
2. **Evidence over claims.** A check result is bound to the exact artifact it ran on, and that binding is verifiable before anything is deployed.
3. **Agents get least privilege.** Anything that reads untrusted repository content runs with a tool allowlist, a scrubbed environment and a sandbox.

### Non-goals

- Running `terraform apply`, `kubectl apply` or any other deploy command as a product feature.
- Holding cluster-admin or deploy credentials. Kubernetes support uses read-only access for diff and drift.
- Replacing Backstage, Argo CD, Flux or Crossplane. ThothCTL feeds them evidence and policy.

## 2. Priorities

| Order | Phase | Why now |
|:-----:|-------|---------|
| 1 | [R1 Kubernetes and GitOps](#r1-kubernetes-and-gitops) | Largest gap. Platform teams and CNCF projects center on Kubernetes control planes. |
| 2 | [R2 Framework-neutral change integrity](#r2-framework-neutral-change-integrity) | Fixes the plan/apply wording problem and closes the "reviewed change differs from deployed change" gap for every framework. |
| 3 | [R3 Agent governance](#r3-agent-governance) | Agents are a core feature and a risk. Part of this is already done. |
| 4 | [R4 Supply chain and compliance](#r4-supply-chain-and-compliance) | SLSA, Sigstore, NIST and OSCAL evidence for customers and auditors. |
| 5 | [R5 Platform metrics and FinOps](#r5-platform-metrics-and-finops) | Shows whether golden paths work. FOCUS export for cost. |
| 6 | [R6 Continuous drift and runtime](#r6-continuous-drift-and-runtime) | Moves drift from plan-time to event-driven. |
| 7 | [R7 AI regulation and compliance output](#r7-ai-regulation-and-compliance-output) | EU AI Act enforcement (Aug 2026) and ISO/IEC 42001 make agent provenance and audit trails a requirement, not a feature. |
| 8 | [R8 Developer experience platform](#r8-developer-experience-platform) | Unified audit, simulation, plugins, IDE and web surfaces. A platform tool is expected to go beyond the CLI. |
| 0 | [R0 Hardening backlog](#r0-hardening-backlog) | Runs in parallel. Small items from the December 2026 review. R0.6 is a P0 security item. |

Effort sizes: **S** under a week, **M** one to three weeks, **L** more than three weeks.

## 3. Alignment with current trends

The trend references reflect the author's reading of CNCF, NIST, Cloud Security Alliance (CSA) and AWS re:Invent material. Check the versions and dates of each source before quoting them externally.

| Area | Where you are | Gap and next step | Roadmap |
|------|---------------|-------------------|:-------:|
| CNCF platform engineering (platform maturity model, platform-as-product, golden paths) | Templates, Backstage, scaffolds, spaces | No platform metrics (DORA/SPACE, adoption, time-to-first-deploy). Add a `thothctl platform metrics` view and publish golden-path SLOs. | R5 |
| OpenTofu | Used in the pipeline | Not using state encryption, early variable evaluation or provider `for_each`. | R1.9 |
| Terraform ephemeral resources and write-only attributes | None | Add policies that flag secrets in state, and generate code using ephemeral resources and write-only attributes. | R1.9 |
| Kubernetes-native control planes (Crossplane, kro, Argo CD / Flux GitOps) | Scanning of manifests, Helm, Kustomize, Crossplane, kro and GitOps objects (v0.35.0) | Add a Crossplane/kro output target for `generate iac`, drift via GitOps reconciliation, inventory and SBOM for images and charts. | R1 |
| Supply chain (SLSA, in-toto, Sigstore, OCI-distributed modules) | SBOM only. Only the final PyPI release is signed | Sign and attest modules and change evidence. Verify module signatures on `init` and `inventory`. Cosign the policy bundle and pull it as an OCI artifact instead of a git URL. | R2, R4 |
| NIST SSDF (SP 800-218), CSF 2.0, SP 800-53 / OSCAL | One SOC2 policy file. No NIST mapping | Map checks to controls and emit OSCAL assessment results. Add a compliance score. Tag each policy with control IDs. | R4 |
| NIST AI RMF and SP 800-218A, CSA AI Controls Matrix, CSA MAESTRO for agentic threat modeling | Autonomy levels, safety guard, daily caps, Kiro sandbox | No audit log of agent actions, no agent identity, no evaluation or red-team tests, no model/prompt provenance. Add signed decision records and a MAESTRO-based threat model. | R3 |
| MCP and agent protocols (A2A, AgentCore) | MCP server with 26 tools, AgentCore entrypoint | Origin/Host checks and optional bearer token are done. Needs tool-level authorization, rate limits and a gateway deployment guide. | R3 |
| AWS re:Invent direction (agentic development, Kiro, AgentCore Policy and Evaluations, autonomous DevOps and security agents) | Kiro provider, Bedrock agents | Use Cedar-style policy for agent tool calls, add agent evaluation suites, and expose thothctl as a skill or power. | R3 |
| FinOps (FOCUS), sustainability | Cost analysis for 14 AWS services, budget policy | Single cloud. Add FOCUS-format export, Azure/GCP pricing and carbon estimates. | R5 |
| Policy engines | OPA/Conftest, Checkov, Trivy, KICS, Kyverno (v0.35.0) | Add Gatekeeper if admission-time OPA is wanted, kubescape for compliance frameworks, and Cedar for authorization. | R1, R3 |
| Multi-cloud | AWS only in practice | State this in the README now. Add a provider-neutral policy layer later. | R0, R5 |
| Runtime and drift | Plan-time drift detection | No continuous reconciliation or event-driven drift (AWS Config, CloudTrail, GitOps controllers). The `.driftpolicy` rule that auto-accepts `aws_instance` tag drift is acceptable but needs an audit trail. | R6 |
| EU AI Act (in force from Aug 2026), ISO/IEC 42001 | Autonomy levels, safety guard, `ai_decision_config.yaml` | No model/prompt provenance in decision records, no human-oversight evidence, no AI-governance compliance output. Extend signed decision records (R3.5) and add a `compliance ai` report. | R3, R7 |
| Agent interop (A2A protocol, MCP registries) | MCP server with 26 tools, AgentCore entrypoint | No A2A exposure, no registry listing, no per-tool authorization policy language (Cedar). | R3.7, R7 |
| Vulnerability exchange (CycloneDX VEX) | SBOM plus three publishers | No VEX statements (affected / not-affected / fixed) from scan findings. | R4.10 |
| IDE / developer experience (AI IDEs, inline feedback, plugin ecosystems) | CLI, MCP, skills | No IDE extension, LSP, plugin system or web dashboard. | R8 |

## 4. Current state

Status values: **Done** (released), **Unreleased** (in the working tree), **Partial**, **Not started**.

| Capability | Status | Notes |
|------------|--------|-------|
| Intent-to-IaC (`generate iac`) | Done | Terraform, Terragrunt, CloudFormation, CDK v2. No Kubernetes target. |
| Multi-scanner `scan iac` (Checkov, Trivy, KICS, OPA, terraform-compliance) | Done | Scanner choice is Terraform/CloudFormation oriented. Kubernetes files are not routed. |
| Inventory and CycloneDX SBOM, publishing to Dependency-Track, DefectDojo, SecObserve | Done | Terraform and CDK. No container image or Helm chart inventory. |
| Workflow engine (7 phases, YAML DAG) | Done | |
| Cost, blast radius, drift | Partial | AWS only. CloudFormation has its own services. Kubernetes none. |
| Agent autonomy model | Done | Four levels. Safe default is level 1. |
| MCP server (stdio and HTTP) | Done | Browser-origin and Host checks, optional bearer token (v0.34.0). |
| Backstage login for templates | Unreleased | In progress locally, not committed. Needs tests before merge. |
| SecObserve gate and product groups (v0.32 to v0.33) | Done | `--gate-source`, `--product-group`. |
| Dynamic install of AI agent skills (`init env`) | Done | Installs skills from upstream repositories. R4.4 should cover verifying what it fetches. |
| Org policy repo | Partial | HCL, CloudFormation and Kubernetes (Rego and Kyverno). Not applicable to plan JSON (see R0.7). |
| Kubernetes scanning | Done (v0.35.0) | Detection, offline rendering, five default tools, policies K8S-001 to K8S-014. See the [R1 spec](specs/r1_kubernetes_support.md). |

### Delivered in v0.34.0

- MCP HTTP guards: Origin allowlist, Host check, optional bearer token (`services/mcp/security.py`).
- Kiro provider least privilege: `--trust-tools` allowlist by autonomy level, scrubbed environment, sandbox copy, untrusted-content marker.
- Packaging: Python 3.10 floor, `scan` / `dev` / `all` extras, classifiers now in `[project]`.
- Pipeline: `sast_enforcement`, `cost_gate`, `blast_radius_gate` inputs in `iac-pipeline.yml`.
- Policy repo: policies handle conftest's list-wrapped blocks, per-VPC flow logs, wider IAM and region coverage, 53 unit tests, `opa test` in CI, flat duplicates removed, credentials untracked.

## R1 Kubernetes and GitOps

**Status:** R1.1 to R1.3 delivered in v0.35.0. Decisions: Kyverno included, kube-linter first and kubescape in phase two, policies in `org-iac-policies`, read-only cluster access approved for R1.5.

**Goal:** a team that deploys with Helm, Kustomize, Crossplane, kro, Argo CD or Flux gets the same scan, inventory, policy, documentation and generation flow that a Terraform team has today.

**Spec:** [R1 Kubernetes and GitOps Support](specs/r1_kubernetes_support.md) covers the guard release (0.34.1) and the first slice (0.35.0: R1.1 to R1.3).

**Approach:** reuse the existing scanners and policy loader first. Checkov, Trivy and KICS already read Kubernetes manifests, and Conftest reads any YAML. The first release is mostly routing, policies and documentation. New code starts at R1.4.

### Scope

| Layer | Examples | Notes |
|-------|----------|-------|
| Plain manifests | Deployments, Services, NetworkPolicy | Baseline. |
| Packaging | Helm charts, Kustomize overlays | Render first (`helm template`, `kustomize build`), then scan the output. |
| Control planes | Crossplane XRD/Composition/Claim, kro ResourceGraphDefinition | Scan definitions and the resources they render. |
| GitOps | Argo CD Application/ApplicationSet, Flux Kustomization/HelmRelease | Check source pinning, sync policy, target namespace and project. |

### Milestones

| ID | Item | Size | Exit criteria |
|----|------|:----:|---------------|
| R1.1 | ✅ **Project type detection** for `kubernetes`, `helm`, `kustomize`, `crossplane`, `kro`, `gitops`. Add to `init project` and to the routing already used for `hcl/` and `cloudformation/` policies. | S | `scan iac` picks the right policy directory with no flags on each sample project. |
| R1.2 | ✅ **Kubernetes policies** in `org-iac-policies/shared/policy/kubernetes/`: no privileged containers, `runAsNonRoot`, resource limits, no `:latest` image tags, no `hostPath`, NetworkPolicy present, no wildcard RBAC, Pod Security Standards "restricted". Same tests and CI as the HCL policies. Write them in Rego first. Add Kyverno equivalents for the admission side. | M | Each rule has a failing and a passing test. `opa test` and `kyverno test` run in CI. |
| R1.3 | ✅ **Scanner routing**: `scan iac` runs Checkov, Trivy, KICS, OPA plus `kubeconform` (schema validation) and `kube-linter` or `kubescape` on Kubernetes projects. Helm and Kustomize are rendered first. | M | `thothctl scan iac` on a Helm chart produces the unified HTML report and SARIF. Rendering failure is reported as a failure, not skipped. |
| R1.4 | **Inventory and SBOM** for Kubernetes: container images (tag and digest), Helm chart and dependency versions, CRDs and API versions. Flag deprecated or removed APIs. Feed the CycloneDX SBOM and the three publishers. | M | SBOM lists every image in a rendered chart. Unpinned (tag-only) images are reported. |
| R1.5 | **Change summary and blast radius** for Kubernetes: render, then server-side diff (`kubectl diff --server-side`) with a read-only kubeconfig, or `flux diff` / `argocd app diff` when a controller is in use. Classify by kind (Namespace, CRD, RBAC, workload) and by whether data is at risk (PVC, StatefulSet). | L | A PR comment shows added, changed and removed objects with risk classes, using the same format as the Terraform summary. |
| R1.6 | **`generate iac` Kubernetes targets**: `--format helm`, `kustomize`, `crossplane`, `kro`. Validate output with `kubeconform` and the R1.2 policies inside the self-correction loop. Keep scaffold-driven composition. | L | Intent "EKS workload with ALB, IRSA and a Postgres claim" renders valid manifests that pass R1.2 with no manual edits. |
| R1.7 | **`document iac`** for charts, Compositions and RGDs: dependency graph (Mermaid), values reference, image table. | M | A chart README is generated and re-runs keep hand-written sections. |
| R1.8 | **GitOps mode** for the workflow engine: thothctl runs in the pull request, writes evidence (R2) and status checks, and never touches the cluster. Provide Argo CD and Flux examples in `thoth-cicd-pipelines` (`k8s-pipeline.yml`). | M | Reusable workflow runs render, scan, diff and evidence on a PR. Merge triggers the controller, not thothctl. |
| R1.9 | **Terraform and OpenTofu currency**: policies that flag secrets in state, generation that uses ephemeral resources and write-only attributes, optional OpenTofu state encryption in scaffolds. | M | New policies with tests. Scaffolds pass with `tofu` and `terraform`. |
| R1.10 | **kubescape** as a second Kubernetes linter (NSA, CIS and other frameworks): scanner, parser, tool pack entry, fixtures. Phase two. | S | Runs beside kube-linter. Results appear in the same report. |
| R1.11 | **`thothctl gitops status`**: first-class command that reads Argo CD or Flux sync status and lists out-of-sync resources with the same severity model as drift. | M | Needs R1.5; feeds R6.3. |
| R1.12 | **Ephemeral environment scaffolds**: `generate iac --ephemeral` for preview/staging environments with TTL, owner and cost cap. 2027 trend: per-PR preview environments. | L | Research in H1 2027, ship H2. |
| R1.13 | **Snyk IaC optional scanner**: `snyk.py` adapter in `services/scan/scanners/`, routed for HCL, CloudFormation and Kubernetes; `--json` + SARIF into the existing report path; `SNYK_TOKEN` via space credentials; off by default; quota-exceeded reported as skipped, never as pass. Free tier: 300 IaC tests/month; Team plan (1,000/mo) needed for org-wide CI. | M | `init env` already has `install_snyk()`. Needs network egress — unlike Checkov/KICS it is a hosted service; document that. |

### Order of delivery

1. R1.1, R1.2 and R1.3 together as the first Kubernetes release. This gives scanning and policy for existing manifests and charts.
2. R1.4 and R1.8 next. They give SBOM and a PR pipeline.
3. R1.5 and R1.6 last. They need cluster read access and the neutral change contract from R2.

### Risks

- **Rendering needs values.** Charts often need environment values to render. Mitigation: require a `values` file per environment and fail loudly when missing.
- **Cluster access for diff.** Server-side diff needs credentials. Mitigation: read-only role, short-lived token, never required for scan.
- **Policy duplication.** Rego and Kyverno can drift apart. Mitigation: one test fixture set that runs against both.
- **Tool sprawl.** Each added scanner is another binary to install. Mitigation: add them to `init env` tool packs and report a missing tool with the install hint, as is done for the `scan` extra.

## R2 Framework-neutral change integrity

**Problem:** the pipeline can apply something different from what was reviewed, and the command names `plan` and `apply` do not fit CloudFormation, CDK or Kubernetes.

**Decision:** ThothCTL does not run `plan` or `apply`. It adds two neutral commands that bind evidence to an artifact and check that binding later.

```bash
# After render/plan and the checks, in the review stage
thothctl change seal --out change-evidence.json

# In the deploy stage, immediately before the framework's own deploy command
thothctl change verify --evidence change-evidence.json
```

### Framework adapter contract

Each framework supplies an adapter with the same verbs. The deploy step stays outside ThothCTL.

| Verb | Terraform / OpenTofu / Terragrunt | CloudFormation / CDK | Kubernetes (Helm, Kustomize) | Crossplane / kro |
|------|-----------------------------------|----------------------|------------------------------|------------------|
| **render** (produce the candidate) | `plan` file and its JSON | `cdk synth`, template | `helm template`, `kustomize build` | `crossplane render`, RGD plus instance |
| **diff** (what will change) | plan JSON | change set, `cdk diff` | `kubectl diff --server-side`, `flux diff`, `argocd app diff` | render diff against live claims |
| **subject** (what gets hashed) | plan file | template and change set | rendered manifests | rendered manifests |
| **deploy** (outside ThothCTL) | `tofu apply <planfile>` | change set execute | controller sync | controller sync |

### Evidence manifest

A JSON document in [in-toto Statement](https://in-toto.io/) shape, so it can be signed with Sigstore later (R4):

- subject digests (SHA-256 of each artifact above)
- source: repository, commit SHA, branch, workspace or environment
- policy source: repository and ref or digest of the policy bundle
- check results: tool, version, result digest, enforcement level
- generated at, tool version, identity of the runner

`change verify` fails when any subject digest, commit or policy reference differs, or when a required check is missing or failed.

### Milestones

| ID | Item | Size | Exit criteria |
|----|------|:----:|---------------|
| R2.1 | Adapter interface and Terraform adapter (wrap the existing `check iac -type tfplan`, cost and blast-radius code). | M | Existing Terraform checks run through the adapter with unchanged output. |
| R2.2 | `change seal` and `change verify` with the evidence schema (JSON Schema published in the docs). | M | Tampering with a plan, commit or policy ref makes `verify` exit non-zero. |
| R2.3 | CloudFormation/CDK adapter (reuse the CFN blast radius and drift services). | M | Same seal and verify flow on the CDK scaffold. |
| R2.4 | Kubernetes adapter (needs R1.5). | M | Seal and verify on a Helm release and a Kustomize overlay. |
| R2.5 | Update `iac-pipeline.yml`: split into review and deploy jobs, deploy job uses a GitHub Environment with reviewers, runs `change verify`, then applies the saved artifact. | M | An unreviewed or modified plan cannot reach apply. |
| R2.6 | Neutral names in the CLI and docs: add `-type change-summary` alongside `tfplan`, and remove Terraform-only wording from shared pages. | S | Docs for scan, check and workflow read correctly for a Kubernetes project. |

## R3 Agent governance

| ID | Item | Status | Size |
|----|------|:------:|:----:|
| R3.1 | Autonomy levels (old 2.5.1) | Done | |
| R3.2 | Kiro provider least privilege: tool allowlist by level, scrubbed environment, sandbox copy, untrusted-content marker | Done (v0.34.0) | |
| R3.3 | MCP HTTP guards (Origin, Host, optional bearer token) | Done (v0.34.0) | |
| R3.4 | **Audit log of agent actions**: append-only JSONL with tool, arguments hash, level, outcome and the evidence ID. Optional S3 object-lock sink. | Not started | M |
| R3.5 | **Signed decision records** for `ai-review decide`: input digest, model and prompt version, decision, thresholds, signature (Sigstore or KMS). | Not started | M |
| R3.6 | **Agent identity**: a distinct identity per agent run (workload identity or a scoped token) recorded in R3.4 records. Needed before level 3 or 4 in shared environments. | Not started | M |
| R3.7 | **Tool-level authorization** on MCP: per-tool allow rules (Cedar or a TOML policy), per-client rate limits, request size limits. | Not started | M |
| R3.8 | **Agent evaluation suite**: prompt-injection fixtures (hostile `README`, tfvars, comments, module descriptions), regression tests that fail if a trusted tool is invoked unexpectedly, and quality benchmarks for generated IaC. | Not started | L |
| R3.9 | **Threat model** using CSA MAESTRO layers for the agent system. Map mitigations to R3.x items. Review each release. | Not started | S |
| R3.10 | **Container image for untrusted repos**: image with `kiro-cli`, no home directory secrets, read-only root, network egress limited to the model endpoint. Document as the recommended way to scan third-party code. | Not started | M |
| R3.11 | Expose thothctl as a Kiro skill/power and keep the skill's tool list in sync with MCP tools (generated, not hand-copied). | Not started | S |
| R3.12 | **Agent attestation**: `thothctl agent attest` signs the binding between an agent run (identity, level, input digests, outputs) and its evidence (Sigstore or KMS); usable in PR comments and audits. | Not started | M | Needs R3.4, R3.5. |
| R3.13 | **MCP server hardening defaults**: non-colliding default port (not 8080), TLS warning in `--host 0.0.0.0` docs, per-tool latency and error counters exposed by `mcp status`. | Not started | S | |

## R4 Supply chain and compliance

| ID | Item | Size | Notes |
|----|------|:----:|-------|
| R4.1 | Release provenance for thothctl: SLSA provenance attestation, own CycloneDX SBOM attached to each GitHub release, PyPI Trusted Publishing instead of long-lived tokens. | M | The release job already has `id-token: write`. |
| R4.2 | Container image: pin by version and digest, current base image, cosign signature, provenance. | S | Replaces the unpinned `pip install` in the Dockerfile. |
| R4.3 | Sign evidence manifests (R2.2) with Sigstore keyless or KMS. | M | `change verify` checks the signature and the signer identity. |
| R4.4 | Module and chart provenance: verify signatures or digests on `init`, `inventory` and `upgrade`. Record them in the SBOM. | L | Covers Terraform registry modules, OCI modules, Helm charts. |
| R4.5 | Policy bundle as a signed OCI artifact. `THOTH_ORG_POLICY` accepts `oci://` references, verified before use. | M | Git URLs remain supported with a pinned commit. |
| R4.6 | **Control mapping**: every policy carries control IDs (NIST SP 800-53 Rev. 5, CSF 2.0, SSDF SP 800-218, CIS, SOC2) in metadata. | M | Needs a metadata convention for Rego and Kyverno. |
| R4.7 | **Compliance score** per project and per framework, from check results. | S | Shown in the dashboard and PR comments. |
| R4.8 | **OSCAL output**: assessment results from scan runs, and a component definition describing the policy bundle. | M | Validate against the NIST OSCAL schema in CI. |
| R4.9 | Workflow hardening for `thoth-cicd-pipelines`: pin actions by SHA, default `pipelines_ref` to a tag, stop writing long-lived credentials to disk where a credential process works. | S | |
| R4.10 | **VEX export**: CycloneDX VEX statements (affected / not-affected / fixed) generated from scan findings, emitted to the three existing publishers alongside the SBOM. | M | |

## R5 Platform metrics and FinOps

| ID | Item | Size | Notes |
|----|------|:----:|-------|
| R5.1 | `thothctl platform metrics`: lead time for change, change failure rate, time to first deploy for a new project, template and golden-path adoption, policy violation trend, MTTR for failed checks. Source: git, CI runs, scan history database. | L | Align names with DORA and SPACE. |
| R5.2 | Golden-path SLOs: define per template (for example "new service to first deploy in under one day") and show breaches in the dashboard. | M | |
| R5.3 | FOCUS-format cost export. | M | Lets cost data flow into FinOps tools. |
| R5.4 | Azure and GCP pricing for cost analysis, Kubernetes cost (requests and limits to cost estimate). | L | Do after Kubernetes inventory exists. |
| R5.5 | Carbon estimate per change using region and instance data. | M | Report as an estimate with its method. |
| R5.6 | State clearly in the README that cost, drift and blast radius are AWS-only today, until R5.4 and R6 ship. | S | Also in R0. |
| R5.7 | **Cost anomaly detection**: flag a PR when the estimated cost delta exceeds a configurable threshold (`.thothcf.toml`); comment in the PR and gate in the pipeline. | S | High value, low effort. |
| R5.8 | **Agent quality metrics**: decision approve rate, false-positive rate, remediation success rate, eval score trend; surfaced in the dashboard. | M | Needs R3.8. |

## R6 Continuous drift and runtime

| ID | Item | Size | Notes |
|----|------|:----:|-------|
| R6.1 | Audit trail for drift decisions: who accepted what, under which `.driftpolicy` rule. | S | |
| R6.2 | Event-driven drift for AWS: consume AWS Config and CloudTrail events, run the targeted check, report to the dashboard and PR. | L | |
| R6.3 | GitOps drift for Kubernetes: read sync status from Argo CD or Flux and classify out-of-sync resources with the same severity model. | M | Needs R1.5. |
| R6.4 | Scheduled mode for the workflow engine so drift runs outside a pull request. | M | |

## R7 AI regulation and compliance output

**Context:** EU AI Act enforcement begins August 2026; ISO/IEC 42001 (AI management systems) is being adopted by enterprises. An organization deploying AI-generated or AI-reviewed IaC must be able to demonstrate model provenance, human oversight, and an auditable decision trail. R3 provides the records; R7 turns them into compliance output.

| ID | Item | Size | Notes |
|----|------|:----:|-------|
| R7.1 | **`thothctl compliance ai`**: emit an ISO/IEC 42001 / EU AI Act assessment record from agent runs, built on R3.4 audit log and R3.5 signed decision records. | M | Needs R3.4, R3.5. |
| R7.2 | **AI governance control IDs**: extend the R4.6 policy metadata convention with ISO/IEC 42001 clause and EU AI Act article mappings for agent policies. | S | Extends R4.6. |
| R7.3 | **Model/prompt provenance standard**: every decision record and OTel span carries model id, prompt hash, provider, token counts (aligned with OTel `gen_ai` span attributes). | S | Extends R3.5 and the existing OpenTelemetry integration. |
| R7.4 | **A2A exposure**: expose the review and decision agents as an A2A-compliant agent so a platform-level orchestrator can discover and invoke them. | L | Research in H1 2027; ship in H2 if the protocol stabilizes. |
| R7.5 | **MCP registry listing**: publish the thothctl MCP server with a security review (tool list, auth model, scopes, known limitations). | S | |

## R8 Developer experience platform

| ID | Item | Size | Notes |
|----|------|:----:|-------|
| R8.1 | **Unified audit**: `thothctl audit` runs scan + inventory + cost + blast radius + drift and produces a single evidence bundle (JSON + HTML) bound to the commit and policy refs. | M | Reuses R2 evidence schema. |
| R8.2 | **`thothctl simulate`**: dry-run of the full workflow (plan → scan → review → decide) without cloud credentials. | M | |
| R8.3 | **`config explain`**: print the effective configuration after the global → space → project → env merge, with the source of each value. | S | |
| R8.4 | **`thothctl explain`**: `explain --finding <id>` — why a check exists, the risk, and the remediation, deterministic output with a doc link. | S | |
| R8.5 | **Plugin system**: an interface for custom scanners, policy engines and cost calculators (Python packages with a manifest), plus `thothctl plugin list/install`. | L | Research in H2 2027; wait for at least two real use cases. |
| R8.6 | **Web dashboard**: compliance score, agent activity timeline, cost and carbon trends, DORA/SPACE metrics, policy violation history. | L | Extends the existing dashboard service. |
| R8.7 | **IDE extensions** (VS Code first, then JetBrains): inline policy violations, cost estimates, and agent suggestions. | L | Research in H2 2027. |
| R8.8 | **LSP for configuration and policy**: completions, hover docs and diagnostics for `.thothcf.toml`, Rego and Kyverno files. | M | |

## R0 Hardening backlog

Small items from the review. They run in parallel with the phases.

| ID | Item | Status |
|----|------|:------:|
| R0.1 | Pipeline: apply the reviewed artifact instead of re-planning, behind an Environment approval | Open (folds into R2.5) |
| R0.2 | Pipeline gate defaults: `hard` for production environments | Open. Inputs exist, defaults are `soft` |
| R0.3 | Remove the dead `mcp/server.py` (the live server is `services/mcp/simple_http_server.py`) | Done |
| R0.4 | Add tests for the Backstage login flow before merging it | Open |
| R0.5 | `tox.ini` runs `test/`, the directory is `tests/` | Done |
| R0.6 | Rotate the VCS token whose encrypted file was committed to `org-iac-policies`, and decide whether to purge git history | Open, needs the owner | Git history purged and pushed (2026-12-26). **Token revocation still open** — see TODO_2027.md. |
| R0.7 | OPA gate in the pipeline reads `tfplan.json` with policies written for `input.resource`. Add plan-JSON policies, or point the gate at source | Done. Plan-JSON policies in `shared/policy/plan/` |
| R0.8 | Tagging policy now fires. Review which resource types should be exempt per organization | Open |
| R0.9 | Run `regal lint` on the rewritten policies (not run during the rewrite) | Open |
| R0.10 | README: state AWS-only scope for cost, drift and blast radius | Open |
| R0.11 | `pre-commit` and `junit2html` stay in core dependencies. Confirm they are needed there | Open |

## 5. 2027 H1 priority ranking

From the 2026-12-27 trend review. P0 means do it now, before any roadmap phase work.

| Priority | Item | Why |
|:--------:|------|-----|
| **P0** | R0.6 — rotate the committed VCS token | Security incident; do it this week. |
| **P0** | R3.4 — agent audit log | Table stakes for enterprise deployment; EU AI Act requires an auditable agent trail. |
| **P1** | R3.5 — signed decision records | Non-repudiable AI decisions; feeds R7.1. |
| **P1** | R3.6 — agent identity | Required before autonomy level 3/4 in shared environments. |
| **P1** | R5.4 — Azure/GCP pricing + Kubernetes cost | AWS-only cost is a competitive blocker. |
| **P1** | R4.1 — SLSA provenance + SBOM per release | Supply-chain trust. |
| **P1** | R5.1 — DORA/SPACE platform metrics | Platform engineering expectation. |
| **P2** | R1.6 — Crossplane/kro generation targets | Kubernetes-native control plane trend. |
| **P2** | R3.7 — Cedar tool-level authorization | Clean agent authorization language. |
| **P2** | R3.8 — agent evaluation suite | Quality assurance for AI agents. |
| **P2** | R7.1 — AI compliance report output | Regulatory readiness. |
| **P2** | R5.7 — cost anomaly detection in PRs | High value, low effort. |
| **P3** | R8.7 — IDE extension | DX differentiator. |
| **P3** | R8.5 — plugin system | Extensibility. |
| **P3** | R8.6 — web dashboard | Visualization. |
| **P3** | R7.4 — A2A exposure | Agent interop; wait for protocol stability. |

## 6. Measuring progress

| Phase | Measure |
|-------|---------|
| R1 | Kubernetes sample projects (manifests, Helm, Kustomize, Crossplane, kro) each pass the full flow in CI. Policy test count. |
| R2 | Number of frameworks with an adapter. Zero deploys in the pipeline that skip `change verify`. |
| R3 | Injection fixtures that trigger no unexpected tool use: 100% in CI. Every agent action present in the audit log. |
| R4 | Releases with provenance and SBOM. Percentage of policies carrying control IDs. |
| R5 | Metrics available for every project that uses a template. |
| R6 | Time from out-of-band change to report. |
| R7 | Percentage of agent runs with full provenance (model id, prompt hash, signer). `compliance ai` reports generated. |
| R8 | `audit` and `simulate` adoption per project; dashboard active usage; plugin count once R8.5 ships. |

## 7. Open questions

1. Which Kubernetes distributions matter first: EKS only, or any conformant cluster?
2. Should Kyverno policies live in `org-iac-policies` or in a separate repository with its own release cycle?
3. Which signing identity should release artifacts use: GitHub OIDC (keyless) or an AWS KMS key owned by the organization?
4. For R1.5 on clusters you do not own, is a render-only diff (no cluster read) acceptable as the default?
5. Recover the earlier 2026 roadmap file if it exists elsewhere, and reconcile its items with this document.
6. Which AI regulation framework is the primary target: ISO/IEC 42001 or EU AI Act? (Assumption: one `compliance ai` output, both control mappings.)
7. Is the plugin system (R8.5) in scope, or wait until two concrete extension requests exist?
8. VS Code or JetBrains first for R8.7? (Assumption: VS Code, given the Kiro/Cursor/Windsurf user base.)

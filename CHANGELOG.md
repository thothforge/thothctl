# Changelog

All notable changes to ThothCTL are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **cdk-nag in the `generate iac` loop for CDK projects.** The generated app must apply a cdk-nag rule pack
  (`CDK_NAG_MISSING`, HIGH, otherwise). cdk-nag findings from `cdk synth` become violations with their
  rule ID and construct path, and reach the self-correction loop; both the current CDK CLI output format and
  the older `[Error at ...]` format are parsed. `--cdk-nag required|warn|off`, `THOTH_CDK_NAG` and
  `[generation.cdk] nag` control it.
- **Cost estimate and budget in `generate iac`.** Generated code is priced from the Terraform plan (with
  `--plan-validation`), CloudFormation templates, or `cdk synth` output, offline. `--max-monthly-cost`,
  `[generation.cost] max_monthly_cost` or `THOTH_MAX_MONTHLY_COST` turn an overrun into a HIGH violation that
  self-correction can fix. Without a budget the estimate is reported only.

### Fixed

- **CloudFormation cost analysis ignored the template.** Properties were passed to the pricing providers with
  CloudFormation names, so `InstanceType: m5.large` was priced as the default `t3.micro`. Properties are now
  mapped to the names the providers read, and `Ref` to a parameter default is resolved.
- **CloudFormation cost analysis crashed on `!Ref`, `!Sub` and other short-form tags.**
- **Blast radius missed dependencies in short-form YAML.** `cfn_blast_radius_service` registered its tag
  constructors in a loop with a late-binding lambda, so every `!Ref`, `!GetAtt` and `!Sub` was read as
  `Transform`. It also changed the process-wide `yaml.SafeLoader`. Both services now use a shared loader
  (`utils/cfn_yaml.py`) that touches no global state.

## [0.38.0] - 2026-12-29

### Added

- **Snyk IaC scanner** (`scan iac -t snyk`) for Terraform, CloudFormation and Kubernetes. Opt-in only.
  The token comes from `SNYK_TOKEN` or from a space (`thothctl scan snyk-token`). A quota or rate
  limit is reported as `SKIPPED`, a missing token or binary as `FAIL`; neither counts as a pass.
  Findings flow into the HTML report, SARIF export and PR summary. Snyk is part of the base tool pack.
- `thothctl scan snyk-token`: save a Snyk token, encrypted, in a space.
- `org-iac-policies` plan-JSON policies (`shared/policy/plan/`) so the pipeline OPA gate checks tags and regions on `tfplan.json`.

### Changed

- **Tool versions refreshed to the latest releases**: Terraform 1.17.3, OpenTofu 1.13.14, Terragrunt 1.2.4,
  tflint 0.66.0, terraform-docs 0.25.1, Terramate 0.17.4, Trivy 0.77.0, OPA 1.23.3, Conftest 0.71.1,
  Checkov 3.4.20, terraform-compliance 1.17.2, Snyk 1.1310.0, kubectl 1.38.0 and **Helm 4.3.3**
  (Helm 4 renders the same output as 3.22 with the flags ThothCTL uses, apart from blank lines).
- OPA, Conftest, tflint and Snyk install at the catalog version with a SHA-256 check, without `sudo`
  or `latest` downloads, like the Kubernetes tools.
- The `scan` extra now installs `checkov>=3.4.20,<4` (was pinned to 3.2.451).
- Scan sub-commands accept hyphenated names (`scan snyk-token`).

### Removed

- **Amazon Q references.** `project bootstrap` and `project upgrade` no longer create, merge or list `.amazonq/`
  files; the scaffold is `.gitignore`, `README.md` and `.pre-commit-config.yaml`. The MCP READMEs point to
  `thothctl mcp register` for Kiro and OpenCode instead of `q mcp add`. The stdio entry point
  `serve_amazon_q` is now `serve_stdio`. `.amazonq` stays in the scanners' directory skip-lists so old
  folders from earlier tools are still ignored.

### Fixed

Found by the 0.37.0 functional test run (`Reports/functional_tests_thothctl_0.37.0_20261229.md`).

- **`scan iac -t opa` reported a pass when conftest could not run.** A policy that fails to load made
  conftest exit 1 with no output, which was read as "0 tests passed". It is now a `FAIL` with conftest's
  error, and `--enforcement hard` fails the pipeline.
- **`check iac -type rules` ignored violations.** It looked for an `exit_code` the scanner never returns,
  so it always printed "All organizational rules passed" and exited 0. It now reads the scan status and
  findings, lists the violations and exits 1. A scan that cannot run also exits 1.
- **The rules compiler wrote invalid or injectable Rego.** Backslashes (`0\.0\.0\.0/0`), quotes, `%`,
  backticks and newlines in rule names, patterns, tags and modules are now escaped. `max_resources_per_file`
  must be an integer. The `require_modules` rule used a wildcard under `not`, which OPA rejects; it is rewritten.
- `generate iac --apply` alone now writes the files (it needed `--no-dry-run` as well).
- `generate iac` exits 1 when generation fails or the provider cannot start, and names the cause
  (for example a missing package) instead of "AI returned no files".
- `generate iac` no longer fails on a first dry run when the output directory does not exist yet.
- `openai` is now a declared dependency. A fresh install could not use `generate iac` or the OpenAI-style providers.
- `mcp status` no longer fails on every machine without the Amazon Q CLI. It checks the Kiro and OpenCode
  config files, and `--client <name>` exits 1 when that client is not registered. The deprecated Amazon Q
  check is removed.
- `check environment` showed banner characters as the thothctl version. The version is now read from the whole output.
- `check project iac` in soft mode no longer says "validation failed" while exiting 0. It says issues were
  found and how to make them fail.
- Cost analysis of Azure and GCP plans is labelled with the provider (title, header, recommendations and region),
  not "AWS".
- Commands can now end with a chosen exit code (`click.exceptions.Exit`) without it being rewritten into a generic error.

## [0.37.0] - 2026-12-29

### Added

- `thothctl project metrics`: DORA metrics (deployment frequency, lead time, change failure
  rate, time to restore) from git release tags. Failure rate and time to restore are proxies
  based on revert, hotfix and rollback commit subjects.
- Cost analysis estimates for Azure (`azurerm_*`) and GCP (`google_*`) Terraform plans from a
  static price catalog, always reported with low confidence.
- Release workflow builds a CycloneDX SBOM, attests SLSA build provenance and the SBOM, and
  attaches the SBOM to the GitHub release. PyPI and TestPyPI publishing uses Trusted Publishing
  instead of API tokens; register a Trusted Publisher on both before tagging.
- **GitOps rules** `GITOPS-001` to `GITOPS-006` and `K8S-015` (plaintext secrets) in the policy repository.
- `helm-gitops` and `kustomize-gitops` project types: `init project`, `init template`, `init env` tool packs, and org structure rules (`rules/helm-gitops.toml`, `rules/kustomize-gitops.toml`). The scaffold repositories are not published yet.
- Kubernetes scans render a Helm chart once per environment (`apps/<app>/chart` with `envs/<env>/values.yaml`).
- A project `.trivyignore` is passed to Trivy in Kubernetes scans.

### Fixed

- Cost analysis no longer fails on plan resources whose `availability_zone` is null.
- `tox.ini` runs `tests/` (it pointed at `test/`). The unused `mcp/server.py` is removed.
- `--kube-version 1.31` is normalized to `1.31.0`. kubeconform rejects the short form.
- Kyverno no longer stops when two scanned files contain the same object. Files are applied in batches.

## [0.36.1] - 2026-12-20

### Fixed

- `thothctl inventory --help` printed two `Error importing module ... check` errors. The stale
  `inventory/commands/check.py` (an old copy of `inventory iac`) did not implement `_execute`
  and could not be loaded. It is removed. Use `thothctl inventory iac`.

## [0.36.0] - 2026-12-20

### Added

- **OpenCode MCP integration.** `thothctl mcp register --client opencode` writes the `mcp`
  entry to `~/.config/opencode/opencode.json` (or `./opencode.json` with `--scope workspace`),
  keeping existing settings. `opencode.jsonc` files are not rewritten; the entry is printed instead.

## [0.35.0] - 2026-12-03

### Added

- **Kubernetes scanning** in `thothctl scan iac`. Manifests, Helm charts, Kustomize overlays,
  Crossplane, kro and Argo CD/Flux objects are detected from file contents and scanned with
  Checkov, kubeconform, kube-linter, Kyverno and OPA/Conftest (Trivy with `-t trivy`).
  Helm charts and Kustomize overlays are rendered offline first, and every tool scans the same
  rendered manifests. Findings point to the chart template or overlay, not to a temporary file.
  New options: `--project-type`, `--values`, `--kube-version`, `--allow-remote-bases`, and a
  `[kubernetes]` section in `.thothcf.toml`.
- **Kubernetes policies** `K8S-001` to `K8S-014` in the policy repository, as Rego and as Kyverno
  `ValidatingPolicy` (CEL). Kyverno 1.20 removed legacy `ClusterPolicy`, so the CEL type is used.
- **`init env --project-type kubernetes`** (also `helm`, `kustomize`) installs `helm`,
  `kustomize`, `kubectl`, `kubeconform`, `kube-linter` and `kyverno`. Each is downloaded,
  verified against its SHA-256 and installed without `sudo`. `check environment` lists them in
  Kubernetes projects only.
- MCP `thothctl_scan_iac` accepts `project_type` and `values`, and validates `tools`.
- A GitHub Actions workflow that runs the test suite with the real Kubernetes tools.

### Fixed

- **A Kubernetes project was reported as clean.** A manifest with a privileged container
  produced "No security issues detected" and exit 0, because detection fell back to Terraform,
  found no stacks and read the empty result as a pass.
- A scan that finds nothing to scan now reports `Nothing to scan` (status `NO_TARGETS`)
  instead of a pass. A Terraform or CloudFormation project with no stacks or templates reports
  `NO_TARGETS` for Checkov. These do not fail `--enforcement hard`. A failed render does.

### Changed

- The default for `scan iac -t` is chosen per project: `checkov` for Terraform, CloudFormation
  and CDK, and the Kubernetes tool set for Kubernetes projects.
- The environment allow-list used for the Kiro sandbox moved to `utils/safe_env.py` and is
  shared with the Kubernetes renderer.

## [0.34.0] - 2026-12-02

### Changed

- **Breaking: `pip install thothctl` no longer installs the scanners.** `checkov` and
  `terraform-compliance` moved to the `scan` extra. Install with
  `pip install "thothctl[scan]"`. `pytest` and `pytest-cov` moved to the `dev` extra.
  The new `all` extra is `scan` plus `telemetry`. The Docker image installs
  `thothctl[scan]`. Missing-scanner errors now name the extra.
- `requires-python` is now `>=3.10`, matching the classifiers and `mcp>=2.0.0`.
  The `argparse` PyPI package was dropped (it is in the standard library).
- `classifiers` and `[project.urls]` sat under `[tool.hatch.metadata]` and were ignored
  by the build. They are now part of `[project]`.

### Fixed

- **A scanner that could not run was reported as a pass.** With Checkov missing, `scan iac`
  printed "All security checks passed" with zero checks and exited 0. It now reports
  `Scan incomplete`, names the failed tool, and fails the gate under `--enforcement hard`.
  The error names the install command (`pip install "thothctl[scan]"`).
- **`thothctl[scan]` under pipx.** Checkov installed in thothctl's own environment was not
  found because that environment is not on `PATH`. Executables are now also looked up next
  to the running interpreter.
- `aiohttp` is now a declared dependency. `inventory iac` imports it, and it was previously
  installed only as a dependency of Checkov, so a core install without the `scan` extra
  would have failed.
- **MCP stdio tools.** `thothctl_check_project` ran `thothctl check project`, which is only a
  command group and printed help. It now runs `check project iac` and accepts `enforcement`.
  `thothctl_check_iac` now accepts `check_type` (so blast radius, cost and drift are reachable),
  `recursive`, `plan_file` and `tftool`. `thothctl_scan_iac` accepts `policy_dir`. Values outside
  the allowed sets are rejected before any command runs.
- `pytest-asyncio` is part of the `dev` extra (an existing async test needs it).

### Security

- **Kiro provider runs with least privilege.** `--trust-all-tools` is replaced by
  `--trust-tools` derived from the autonomy level (read-only by default). Kiro runs in a
  sandbox copy of the project without `.git`, state files, `*.tfvars`, keys, `.env`,
  symlinks or `.kiro/settings` and `.kiro/hooks`, with a scrubbed environment. Repository
  text is marked as untrusted in the prompt. Shell and web tools need operator
  environment variables (`THOTHCTL_KIRO_ALLOW_SHELL`, `THOTHCTL_KIRO_ALLOW_WEB`) and
  cannot be enabled from a repository's `.thothcf.toml`.
  `THOTHCTL_KIRO_UNSAFE_TRUST_ALL=1` restores the old behavior.
- **HTTP MCP server rejects browser-origin and DNS-rebinding requests.** The wildcard CORS
  policy is removed. Requests with a non-allow-listed `Origin` get 403, and `Host` must be
  a loopback name when bound to loopback. New `--allow-origin` option. Optional bearer
  token with `--auth-token` or `THOTHCTL_MCP_TOKEN`; authentication stays off by default.

### Documentation

- Added the [2026 roadmap](docs/framework/roadmap_2026.md), which prioritizes Kubernetes
  and GitOps support and replaces the deprecated FdI roadmap.
- Install instructions now use `thothctl[scan]` where scanning is part of the flow.
  Added a Kiro security model section to the `generate iac` docs.

## [0.33.1] - 2026-10-30

### Fixed

- **SecObserve under-reported multi-stack Checkov findings.** Every finding was
  published with a generic `/main.tf` path, so distinct resources and stacks that
  violated the same rule collapsed into a single SecObserve observation (e.g. 80
  Checkov failures surfaced as ~5). Findings now carry a real, stack-qualified
  path (`stacks/<name>/main.tf`), derived from the per-stack report directory and
  Checkov's absolute paths. The generated SARIF also adds per-resource
  `partialFingerprints` and `logicalLocations`, so same-rule findings on different
  resources at the same file/line are no longer merged.

## [0.33.0] - 2026-10-30

### Added

- **SecObserve product groups** — new `--product-group` option for `scan iac`
  (with `--publish-to secobserve`) and `inventory iac` (with `--publish-sbom secobserve`),
  plus `SECOBSERVE_PRODUCT_GROUP` and `[integrations.secobserve].product_group`.
  Products created by ThothCTL are placed in the group, which is created if needed.
  Existing products are never moved; a warning is shown instead. Using the option
  without SecObserve is a usage error.

### Fixed

- SBOM uploads to SecObserve now send the configured `origin_service` as the
  SecObserve `service` (previously only scan uploads did).

## [0.32.0] - 2026-10-30

### Added

- **SecObserve security gate enforcement** — new `scan iac --gate-source local|secobserve|both`
  option (default `local`). With `secobserve`, the product security gate is read after
  publishing and decides pass/fail under `--enforcement hard`. With `both`, the scan fails if
  either the local or the SecObserve gate fails. A new "SecObserve Security Gate" panel shows
  the status, open counts, thresholds and a product link.
  - The gate fails closed: if it can't be evaluated (unreachable, product/branch not found),
    it counts as failed.
  - Thresholds follow SecObserve's own rule: the product group overrides the product, then
    global settings apply, and unset thresholds count as 0.
  - Non-default branches are evaluated by ThothCTL from branch counts, because SecObserve
    only gates the default branch.
  - Requires `--publish-to secobserve`; using it without that is a usage error.

### Changed

- **SecObserve publishing is per tool.** Each tool is uploaded in its own stable file
  (`kics-results.sarif`, `thothctl-<tool>.sarif`) with the tool name as service, unless
  `origin_service` is set. Previously checkov and other non-KICS tools used service
  `thothctl-scan`; existing findings under that service are not resolved automatically.
- Completed tools are always uploaded, even with no findings, so fixed findings are resolved
  in SecObserve. Tools that were skipped, failed or timed out are not uploaded, so their
  history is kept.
- `build_sarif()` has a new `include_empty` option to emit runs for tools with no findings.

### Fixed

- SecObserve product lookup now matches the exact name. The API's `name` filter matches
  substrings, so a product could be confused with another one whose name contains it.
- Click usage errors raised by `ClickCommand`-based commands now exit with code 2
  instead of being wrapped as a generic error (exit 1).

## [0.31.3] - 2026-10-30

### Fixed

- `scan iac --publish-to secobserve`: when KICS ran with other tools, only KICS findings
  were published. Now all tools are published without duplicates.
- Native SARIF is only uploaded for tools that ran in the current scan. Stale files and the
  `--output sarif` file are ignored, and the user's `--output sarif` file is no longer
  overwritten.
- The SecObserve publisher sent the service in the `origin_service` form field, which the API
  ignores. It now uses `service`, so observations are linked to a service.

## [0.31.2] - 2026-10-29

### Fixed

- OPA scanner: wrong relative import of `org_policy_loader` raised `ImportError` when
  `THOTH_ORG_POLICY` was set.

### Changed

- CDK technical-debt score is now weighted by semver gap (patch < minor < major) instead of a
  flat outdated/total ratio. The inventory summary counts nested components.
- `generate iac` caches the system prompt and reuses it across generation and self-correction.
  Only the files with violations are sent back for fixing.

## [0.31.1] - 2026-10-28

### Fixed

- MCP server reports its version in `serverInfo`, and `mcp register` writes the
  `disabled`/`autoApprove` keys used by Kiro CLI v3 `mcp.json`.

## [0.30.0] - 2026-09-22

### Fixed

- **Intent-to-IaC plan validation** — per-stack plan validation is now skipped for
  terragrunt projects when no `stack_path` is given (previously it wrote stray `.tf`
  files into the project root and ran `terragrunt plan` against `root.hcl`).
  Single-mode validation now routes `full-project` mode to `validate_full_project`.
- **HCL-aware block stripping** — `terraform {}` / `provider {}` removal now uses a
  string/comment-aware brace scanner that correctly handles arbitrarily nested
  blocks (e.g. `backend`, `assume_role`, `default_tags`) and braces inside strings
  or comments, replacing the previous single-level regex.
- Added a missing module logger in `generate iac` CLI (undefined `logger` in the
  history-save error handler).

### Added

- **`--plan-filter` wiring** — the flag (plus `THOTH_PLAN_FILTER` env and
  `[generation.plan].stack_filter`) is now honored end-to-end; `validate_full_project`
  routes to `validate_filtered` when set.
- **Real dependency-graph diagrams** — composition-mode architecture diagrams now
  render actual `depends_on` edges and layer subgraphs (new `_build_stack_diagram`)
  instead of inferred/hardcoded edges.
- **Raw-response debugging** — the raw AI response is persisted to generation history
  on parse failure (new `raw_response` column + idempotent migration) and surfaced in
  the CLI.
- Single-mode `--mode project` now resolves `#{...}#` placeholders (previously only
  the composition path did).

### Changed

- Unified self-correction into a shared loop (with stagnation detection) used by both
  single and composition paths; deduplicated stack file processing.
- `generation_tokens` is now estimated consistently across single and composition modes.
- Removed dead scaffold helpers; added a public `ScaffoldLoader.scaffold_dir` property;
  warn when scaffold examples are unavailable (missing `gh` CLI).

## [0.29.0] - 2026-09-15

### Added

- **Agent Autonomy Model** (Phase 2.5.1) — a graduated 4-level governance framework
  for AI agents, aligned with the industry-standard "4 Levels of Agentic Development"
  (Weave Intelligence), replacing the previous binary auto-decision switch.
  - New `services/ai_review/config/autonomy.py`: `AutonomyLevel` / `AutonomyConfig`,
    `.thothcf.toml [agent.autonomy]` loader with per-level tool allow/deny lists
  - **Deny-beats-allow** tool resolution with `*` wildcard support
  - Action-to-level gating (read-only → L1, PR decisions → L2, auto-merge → L3,
    apply/destroy → L4)
  - **Safe-by-default**: Level 1 (read-only) when unconfigured; malformed config
    never escalates privilege
  - Enforced as the first check in `SafetyGuard.can_take_action` (optional
    `autonomy_level` param — fully backward compatible)
  - New `--autonomy [suggest|draft|validate|execute]` flag on `ai-review decide`
  - 27 unit tests; design spec at `docs/framework/specs/phase2.5.1_autonomy_model.md`

### Documentation

- Aligned the GitHub README with the current v0.28 state (Intent-to-IaC, workflow
  engine, MCP v2.0, security-platform publishing, Kiro provider) and pointed docs
  to the official ReadTheDocs site
- Added an **Agent Autonomy Levels** section to the AI Review command docs

## [0.28.0] - 2026-08-23

### Added

- **Dependency-Track SBOM publishing** (`--publish-sbom dependency-track`)
  - Publishes CycloneDX SBOM to OWASP Dependency-Track via PUT /api/v1/bom
  - Auto-creates project if it doesn't exist (autoCreate=true)
  - Config via env vars (`DTRACK_URL`, `DTRACK_API_KEY`) or `.thothcf.toml`
  - Supports project UUID (`DTRACK_PROJECT_UUID`) for existing projects
  - Supports parent project hierarchy for multi-project orgs
  - BOM sanitization for DTRACK v5.x compatibility (strips unsupported CycloneDX 1.6 fields)
  - Resolves project name from SBOM metadata when not configured
  - 31 unit tests covering all paths
- **DefectDojo SBOM publishing** (`--publish-sbom defectdojo`)
  - Publishes CycloneDX SBOM to OWASP DefectDojo via /api/v2/reimport-scan/
  - Token-based authentication
  - Auto-creates product, product type, and engagement
  - Deduplication and close-old-findings support
  - Config via env vars (`DEFECTDOJO_URL`, `DEFECTDOJO_TOKEN`) or `.thothcf.toml`
  - 21 unit tests covering all paths
- **SecObserve SBOM + scan publishing** (`--publish-sbom secobserve` / `--publish-to secobserve`)
  - CycloneDX SBOM → license component tracking via `/api/import/file_upload_sbom_by_name/`
  - Scan findings → observations via SARIF through `/api/import/file_upload_observations_by_name/`
  - APIToken authentication (SecObserve's custom format)
  - Auto-creates product, .localhost domain resolution for Traefik setups
  - Supports all scanners: Checkov, Trivy, KICS, OPA/Conftest (all via SARIF)
  - Config via env vars (`SECOBSERVE_URL`, `SECOBSERVE_API_TOKEN`) or `.thothcf.toml`
- **Kiro CLI as AI provider** for Intent-to-IaC generation (`--provider kiro`)
  - Uses Kiro headless mode (`kiro-cli chat --no-interactive --trust-all-tools`)
  - Tool-augmented generation: reads project files, searches docs, validates output
  - Custom agent support: `--model <agent-name>` maps to `.kiro/agents/<name>.yaml`
  - 5-strategy JSON extraction for robust parsing of mixed agent output
  - Recursion guard via `THOTHCTL_KIRO_PROVIDER_ACTIVE` env var prevents infinite loops
- New provider registered in `code_generator.py` factory alongside ollama/bedrock/openai/azure
- Updated `generate iac` CLI to accept `kiro` as a valid provider choice
- **DefectDojo scan results publishing** (`thothctl scan iac --publish-to defectdojo`)
  - Publishes Checkov, Trivy, KICS findings with native scan types
  - OPA/Conftest results published via SARIF format
  - Auto-creates product and per-tool engagements
  - 80 unit tests total across all new features

### Docs

- Updated `generate_iac.md` with Kiro provider section, setup guide, and tradeoffs
- Updated `inventory_iac.md` with Dependency-Track and DefectDojo integration sections
- Added prerequisites documentation for both platforms
- Updated What's New for v0.28.0

### Fixed

- **CycloneDX SBOM: populate `group` field** for module components
  - Registry modules: group = namespace (e.g., `terraform-aws-modules`)
  - Local modules: group = `local`
  - Providers: group = publisher (e.g., `hashicorp`)
- **CycloneDX SBOM: recursive file search** — find SBOM in `Reports/inventory/` subdirectory
- **Dependency-Track compatibility** — sanitize BOM to remove CycloneDX 1.6 fields unsupported by DTRACK v5.0.x (`attestations`, `definitions`, `formulation`, lifecycle phase `deploy`)

## [0.27.7] - 2026-08-14

### Fixed

- Document command: fix `graph.svg` generation for Terragrunt projects

## [0.27.5] - 2026-08-14

### Fixed

- Document command: correct Terragrunt DAG graph command order for v0.99+

### Docs

- Update MCP tools list (26 tools) and generate iac documentation

## [0.27.3] - 2026-08-14

### Added

- **MCP: expose `generate iac` via MCP** with full capabilities (intent, mode, composition, self-correction)
- Dashboard: Generation History tab for intent-to-IaC runs

## [0.27.2] - 2026-08-14

### Security

- Harden intent-to-IaC pipeline before MCP exposure (input validation, output sanitization)

## [0.27.1] - 2026-08-14

### Added

- **`--mode blueprint|project` flag** for `generate iac` output
  - `blueprint`: produces `#{...}#` placeholders for IDP/Backstage consumption
  - `project`: resolves values from space config + intent, ready to deploy

## [0.27.0] - 2026-08-14

### Added

- **Secure plan validation** for Intent-to-IaC (Phase 1.10)
  - Per-stack + full-project plan via Terragrunt v0.99+ native commands
  - `--iam-assume-role`, `--provider-cache`, `--graph` support
  - Convergence detection and JSON repair
  - Self-correction loop: plan failure → regenerate → re-plan (max iterations)

## [0.26.1] - 2026-08-13

### Added

- **Scaffold-driven composition** — multi-stack generation grounded in official scaffolds
  - `ScaffoldLoader`: fetch and parse scaffold structure from GitHub
  - `IntentDecomposer`: break complex intents into per-stack responsibilities
  - `ProjectAssembler`: assemble multi-stack projects with correct inter-stack references
  - Scaffold completeness validation

### Fixed

- Composition mode generates pure TF per stack (not nested terragrunt projects)
- Remove `terraform{source}` from `terragrunt.hcl` (module source belongs in `main.tf`)
- Update tests for OPA v1 syntax

## [0.26.0] - 2026-08-11

### Added

- **Composition-aware Intent-to-IaC generation** (Phase 1.9)
  - Multi-stack decomposition from single intent
  - Auto-fetch official scaffold from GitHub for composition context
  - Few-shot context from scaffold examples (replaces hardcoded prompts)

## [0.25.8] - 2026-08-06

### Added

- Enforce `.thothcf.toml` org policy rules at Intent-to-IaC generation time (Phase 2.4)

## [0.25.3] - 2026-07-30

### Added

- **Phase 2 Policy Engine**: OPA/Conftest integration with org policy repos
- Intent-to-IaC improvements (context builder, validation loop)
- **MCP v2.0 protocol upgrade** (Starlette HTTP + stdio modes)
- CDK and CloudFormation scaffolds added to Official Scaffolds

## [0.25.0] - 2026-07-29

### Added

- **Custom workflow engine**: YAML DAG pipelines with `depends_on`, conditions, failure handling
- `thothctl workflow run --file .thothcf_workflow.yaml` command
- **Auto-update check**: non-blocking cached version check against PyPI (24h TTL)
- **MCP server**: 22+ tools exposed via Model Context Protocol
- **CDK v2 inventory support**: dependency tracking for CDK projects
- Categorized CLI help output (DevSecOps, Project Lifecycle, Governance, Utilities)
- `--changed-only` flag for workflow phases (git-aware scoping)

### Improved

- Major developer experience improvements across CLI output and error messages

## [0.24.0] - 2026-07-23

### Added

- **DevSecOps SDLC workflow engine** with 7 phases (Plan → Monitor)
- `thothctl workflow devsecops --phase <phase>` command
- Phases: plan, develop, build, test, secure, deploy, monitor
- Composite phases: `all`, `pre-deploy`
- `--enforcement soft|hard` mode
- Spinner animation and live progress during phase execution
- Dashboard enhancements: Technical Debt Metrics, cost aggregation

### Improved

- OPA scanner: show policy repo URL, exclude non-IaC files
- Dashboard: project name overflow fix, scan tools detection

---

## Earlier Releases

For releases prior to v0.24.0, see the [git history](https://github.com/thothforge/thothctl/commits/main).

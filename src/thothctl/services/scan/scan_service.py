import logging
import os
import time
from os import path
from pathlib import Path
from typing import Dict, List, Tuple

from colorama import Fore

from ...utils.common.create_compliance_html_reports import (
    ComplianceReportGenerator,
    ReportConfig,
)
from ...utils.common.create_html_reports import HTMLReportGenerator
from ...utils.common.delete_directory import DirectoryManager
from ...utils.platform_utils import find_executable
from .kubernetes import K8S_TYPES, discover
from .kubernetes.runner import (
    DEFAULT_TOOLS as K8S_DEFAULT_TOOLS,
    K8S_ONLY_TOOLS,
    SUPPORTED_TOOLS as K8S_SUPPORTED_TOOLS,
    KubernetesOptions,
    KubernetesScanRunner,
    status_result,
)
from .report_parser import parse_checkov_dir, parse_tool_result

# from .scanners.tfsec import TFSecScanner
from .scanners.checkov import CheckovScanner
from .scanners.kics import KICSScanner
from .scanners.snyk import SnykScanner
from .scanners.opa import OPAScanner
from .scanners.scan_reports import ReportProcessor, ReportScanner
from .scanners.scanners import Scanner, ScanOrchestrator
from .scanners.terraform_compliance import TerraformComplianceScanner
from .scanners.trivy import TrivyScanner


def debug_print(message: str) -> None:
    """Print debug message only if debug mode is enabled."""
    if os.environ.get("THOTHCTL_DEBUG") == "true":
        print(f"[DEBUG] {message}")


def verbose_print(message: str) -> None:
    """Print verbose message if verbose or debug mode is enabled."""
    if (
        os.environ.get("THOTHCTL_DEBUG") == "true"
        or os.environ.get("THOTHCTL_VERBOSE") == "true"
    ):
        print(f"[INFO] {message}")


# thothctl/application/scan_service.py (Application Layer)


class ScanService:
    """Application service for managing security scans."""

    def __init__(self):
        self.available_scanners = {
            "trivy": Scanner("trivy", TrivyScanner()),
            "checkov": Scanner("checkov", CheckovScanner()),
            "kics": Scanner("kics", KICSScanner()),
            "opa": Scanner("opa", OPAScanner()),
            "snyk": Scanner("snyk", SnykScanner()),
            "terraform-compliance": Scanner(
                "terraform-compliance", TerraformComplianceScanner()
            ),
        }
        self.logger = logging.getLogger(__name__)

    def execute_scans(
        self,
        directory: str,
        reports_dir: str,
        selected_tools: List[str],
        options: Dict[str, Dict],
        tftool: str = "tofu",
        max_workers: int = 2,
        compact: bool = False,
    ) -> Dict[str, Dict]:
        """Execute selected security scans."""
        try:
            report_generator = ComplianceReportGenerator(
                output_dir=reports_dir,
                config=ReportConfig(page_size="A0", orientation="Landscape"),
            )
            scanner = ReportScanner()
            processor = ReportProcessor(
                scanner=scanner,
                report_generator=report_generator,
                # teams_notifier=teams_notifier
            )

            if options is None:
                options = {}

            # Validate and prepare scanners
            scanners = [
                tool
                for tool in selected_tools
                if tool in self.available_scanners or tool in K8S_ONLY_TOOLS
            ]

            if not scanners:
                raise ValueError("No valid scanners selected")
            requested_tools = list(selected_tools)

            # Create orchestrator and run scans
            self.logger.info(f"Executing scans with options: {options}")
            reports_path = path.join(directory, reports_dir)
            # Ensure clean reports directory

            if path.exists(reports_dir):
                verbose_print("Clean up Directory")
                for t in selected_tools:
                    verbose_print(f"Removing {path.join(reports_path, t)}")
                    p = path.join(reports_path, t)
                    if path.exists(p):
                        DirectoryManager.ensure_empty_directory(
                            p, verbose=options.get("verbose", False), force_close=True
                        )
            results = {}
            total_issues = 0

            # Which project families to scan. Private keys are set by the scan command.
            override = options.pop("_project_type_override", None) or "auto"
            tools_explicit = options.pop("_tools_explicit", True)
            k8s_settings = options.pop("_kubernetes", None)
            k8s_project = None
            if override == "auto" or override in K8S_TYPES:
                k8s_project = discover(directory)
                if override in K8S_TYPES and override not in k8s_project.types:
                    k8s_project = None
            run_kubernetes = k8s_project is not None and k8s_project.found
            if override in K8S_TYPES:
                run_legacy = False
            elif override != "auto":
                run_legacy = True
            else:
                # Anything that is not Kubernetes keeps the established flow, including
                # directories with no IaC, so existing behavior does not change.
                run_legacy = self._has_legacy_iac(directory) or not run_kubernetes

            # A missing Checkov must be an explicit failure. Without this the
            # absence of reports is parsed as "no findings".
            if run_legacy and "checkov" in selected_tools and not find_executable("checkov"):
                message = (
                    "Checkov executable not found. "
                    'Install the scanners with: pip install "thothctl[scan]"'
                )
                self.logger.error(message)
                print(f"{Fore.RED}❌ {message}{Fore.RESET}")
                results["checkov"] = {
                    "status": "FAIL",
                    "error": message,
                    "report_data": {},
                    "issues_count": 0,
                    "findings": [],
                }
                selected_tools = [t for t in selected_tools if t != "checkov"]

            # Detect project type for scanner routing
            project_type = self.detect_project_type(directory)
            self.logger.info(f"Detected project type: {project_type}")
            options["_project_type"] = project_type

            # Process Checkov reports if selected
            if run_legacy and "checkov" in selected_tools:
                checkov_reports_path = path.join(reports_path, "checkov")
                nothing_scanned = False

                if project_type in ("cloudformation", "cdk"):
                    # CloudFormation/CDK: scan templates directly with --framework cloudformation
                    cfn_options = dict(options.get("checkov", {}))
                    cfn_options["framework"] = "cloudformation"
                    templates = (
                        self._find_cdk_templates(directory)
                        if project_type == "cdk"
                        else self._find_cloudformation_templates(directory)
                    )
                    if templates:
                        self.logger.info(
                            f"Scanning {len(templates)} CloudFormation templates with Checkov"
                        )
                        scanner = self.available_scanners.get("checkov")
                        for template in templates:
                            try:
                                scanner.execute_scan(
                                    directory=str(Path(template).parent),
                                    reports_dir=str(checkov_reports_path),
                                    options=cfn_options,
                                    tftool=tftool,
                                )
                            except Exception as e:
                                self.logger.warning(
                                    f"Checkov CFN scan failed for {template}: {e}"
                                )
                    else:
                        self.logger.info(
                            "No CloudFormation templates found for Checkov"
                        )
                        nothing_scanned = True
                else:
                    # Terraform: use recursive scan (existing behavior)
                    stack_results = self._recursive_terraform_scan(
                        directory=directory,
                        reports_dir=checkov_reports_path,
                        options=options.get("checkov", {}),
                        tftool=tftool,
                        max_workers=max_workers,
                        compact=compact,
                    )
                    nothing_scanned = not stack_results

                # Process the directory to generate HTML/compliance reports
                checkov_scan_dir = path.join(checkov_reports_path, "security-scan")
                if path.exists(checkov_scan_dir):
                    processor.process_directory(
                        directory=checkov_scan_dir, report_tool="checkov"
                    )

                # Parse all Checkov results using unified parser
                checkov_report = parse_checkov_dir(checkov_reports_path)
                if nothing_scanned:
                    # No stacks or templates were scanned. An empty result is not a pass.
                    checkov_report.status = "NO_TARGETS"
                    checkov_report.error_message = (
                        "No Terraform stacks or CloudFormation templates found"
                    )

                results["checkov"] = {
                    "status": checkov_report.status,
                    "error": checkov_report.error_message,
                    "report_path": checkov_report.report_path,
                    "detailed_reports": checkov_report.detailed,
                    "issues_count": checkov_report.issues_count,
                    "report_data": checkov_report.to_report_data(),
                    "findings": [
                        {
                            "id": f.id,
                            "severity": f.severity,
                            "title": f.title,
                            "resource": f.resource,
                            "file": f.file,
                            "line": f.line,
                        }
                        for f in checkov_report.findings
                    ],
                }
                total_issues += checkov_report.issues_count

                self.logger.info(
                    f"Checkov results: passed={checkov_report.passed}, "
                    f"failed={checkov_report.failed}, skipped={checkov_report.skipped}, "
                    f"errors={checkov_report.errors}"
                )

            # Run other scanners (excluding checkov which is handled above)
            other_scanners = [
                self.available_scanners[tool]
                for tool in selected_tools
                if run_legacy and tool in self.available_scanners and tool != "checkov"
            ]
            if other_scanners:
                orchestrator = ScanOrchestrator(other_scanners)
                scan_results = orchestrator.run_scans(directory, reports_path, options)

                # Normalize results using unified parser
                for tool, raw_result in scan_results.items():
                    tool_report = parse_tool_result(tool, raw_result)
                    results[tool] = {
                        "status": tool_report.status,
                        "report_path": tool_report.report_path,
                        "report_data": tool_report.to_report_data(),
                        "issues_count": tool_report.issues_count,
                        "error": tool_report.error_message,
                        "findings": raw_result.get("findings", []),
                    }
                    total_issues += tool_report.issues_count

            if run_kubernetes:
                if tools_explicit:
                    k8s_tools = [t for t in requested_tools if t in K8S_SUPPORTED_TOOLS]
                else:
                    k8s_tools = list(K8S_DEFAULT_TOOLS)
                runner = KubernetesScanRunner(
                    k8s_project,
                    reports_path,
                    KubernetesOptions.from_dict(k8s_settings),
                )
                k8s_results = runner.run(k8s_tools, explicit=tools_explicit) if k8s_tools else {}
                for tool, tool_result in k8s_results.items():
                    # In a mixed repository keep the Terraform and Kubernetes results apart.
                    key = f"{tool}@kubernetes" if tool in results else tool
                    results[key] = tool_result
                    total_issues += tool_result.get("issues_count", 0)

            # Kubernetes-only tools requested for a project that has none.
            if not run_kubernetes:
                for tool in K8S_ONLY_TOOLS:
                    if tool in requested_tools and tool not in results:
                        results[tool] = status_result(
                            "NO_TARGETS", f"{tool} applies to Kubernetes projects only"
                        )

            # Add total issues to results
            results["summary"] = {"total_issues": total_issues}

            # Generate per-stack HTML reports with index browsing
            try:
                generator = HTMLReportGenerator()
                checkov_scan_path = path.join(reports_path, "checkov", "security-scan")
                if path.exists(checkov_scan_path):
                    generator.create_html_reports(
                        directory=checkov_scan_path, mode="simple"
                    )
            except Exception as e:
                self.logger.warning(f"Per-stack HTML report generation failed: {e}")

            return results

        except Exception as e:
            self.logger.error(f"Scan execution failed: {e}")
            raise

    def _recursive_terraform_scan(
        self,
        directory: str,
        reports_dir: str,
        options: Dict,
        tftool: str,
        max_workers: int = 2,
        compact: bool = False,
    ) -> Dict[str, Dict]:
        """
        Recursively scan directories for Terraform files and run Checkov.

        Optimized for memory-constrained CI agents (4 CPU / 8 GB):
        - Parallel execution with controlled concurrency (max_workers)
        - GC runs after each completed scan to free memory
        - compact flag reduces checkov output memory usage
        """
        import gc
        from concurrent.futures import ThreadPoolExecutor, as_completed

        results = {}
        scanner = self.available_scanners.get("checkov")
        if not scanner:
            raise ValueError("Checkov scanner not available")

        # Collect all scannable stack directories
        stacks = self._find_terraform_stacks(directory)

        if not stacks:
            self.logger.info(f"No terraform stacks found in {directory}")
            return results

        self.logger.info(
            f"Found {len(stacks)} terraform stacks to scan (workers={max_workers})"
        )
        print(
            f"{Fore.MAGENTA}\n \U0001f50e Found {len(stacks)} stacks to scan (parallel={max_workers})"
        )

        scan_options = dict(options)
        if compact:
            scan_options["compact"] = True

        def _scan_stack(stack_dir: str) -> Tuple[str, Dict]:
            print(f"{Fore.MAGENTA} \n \U0001f50e {stack_dir}")
            try:
                result = scanner.execute_scan(
                    directory=str(stack_dir),
                    reports_dir=str(reports_dir),
                    options=scan_options,
                    tftool=tftool,
                )
                return (stack_dir, result)
            except Exception as e:
                self.logger.error(f"Error scanning {stack_dir}: {e}")
                return (stack_dir, {"status": "FAIL", "error": str(e)})

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(_scan_stack, s): s for s in stacks}
            for future in as_completed(futures):
                stack_dir, result = future.result()
                results[stack_dir] = result
                gc.collect()

        return results

    def _find_terraform_stacks(self, directory: str) -> List[str]:
        """Find all directories containing main.tf or tfplan.json."""
        stacks = []
        root = Path(directory)
        if (root / "main.tf").exists() or (root / "tfplan.json").exists():
            stacks.append(str(root))
        for d in sorted(root.rglob("*")):
            if not d.is_dir():
                continue
            if any(part.startswith(".") for part in d.relative_to(root).parts):
                continue
            if (d / "main.tf").exists() or (d / "tfplan.json").exists():
                stacks.append(str(d))
        return stacks

    def detect_project_type(self, directory: str) -> str:
        """Detect IaC project type from directory contents.

        Returns:
            One of: 'terraform', 'cloudformation', 'cdk'
        """
        root = Path(directory)
        has_tf = bool(list(root.rglob("*.tf"))[:1])
        has_terragrunt = bool(list(root.rglob("terragrunt.hcl"))[:1])
        has_cdk_out = (root / "cdk.out").is_dir()
        has_cdk_json = (root / "cdk.json").exists()
        has_cfn = bool(self._find_cloudformation_templates(directory)[:1])

        if has_cdk_out or has_cdk_json:
            return "cdk"
        if has_cfn and not has_tf and not has_terragrunt:
            return "cloudformation"
        if has_tf or has_terragrunt:
            return "terraform"
        if has_cfn:
            return "cloudformation"
        return "terraform"

    def _has_legacy_iac(self, directory: str) -> bool:
        """True when Terraform, Terragrunt, CDK, CloudFormation or a tfplan.json is present."""
        root = Path(directory)
        if (root / "cdk.out").is_dir() or (root / "cdk.json").exists():
            return True
        if next(root.rglob("*.tf"), None) or next(root.rglob("terragrunt.hcl"), None):
            return True
        if next(root.rglob("tfplan.json"), None):
            return True
        return bool(self._find_cloudformation_templates(directory)[:1])

    def _find_cloudformation_templates(self, directory: str) -> List[str]:
        """Find CloudFormation template files (YAML/JSON with Resources key)."""
        templates = []
        root = Path(directory)
        exclude = {
            ".terraform",
            ".git",
            "node_modules",
            ".terragrunt-cache",
            "Reports",
            "cdk.out",
            ".venv",
            "venv",
        }

        for f in sorted(root.rglob("*")):
            if not f.is_file():
                continue
            if f.suffix not in (".yaml", ".yml", ".json"):
                continue
            if any(part in exclude for part in f.parts):
                continue
            if f.stat().st_size < 20 or f.name.startswith("."):
                continue
            # Quick check for CFN markers without full parsing
            try:
                head = f.read_text(errors="ignore")[:2000]
                if (
                    "AWSTemplateFormatVersion" in head
                    or ('"Resources"' in head and '"Type"' in head)
                    or ("Resources:" in head and "Type:" in head)
                ):
                    templates.append(str(f))
            except Exception:
                continue

        return templates

    def _find_cdk_templates(self, directory: str) -> List[str]:
        """Find CDK synthesized templates in cdk.out/."""
        templates = []
        cdk_out = Path(directory) / "cdk.out"
        if not cdk_out.is_dir():
            return templates
        for f in cdk_out.glob("*.template.json"):
            templates.append(str(f))
        return templates


def recursive_scan(
    directory: str,
    tool: str,
    reports_dir: str,
    features_dir: str = "",
    options=None,
    tftool="tofu",
):
    """
    Recursive Scan according to the tool selected.
    """
    try:
        # Initialize scanner
        scanner = CheckovScanner()

        # Scan current directory if it contains terraform files
        if (Path(directory) / "main.tf").exists() or (
            Path(directory) / "tfplan.json"
        ).exists():
            print(f"⚠️ Found terraform files in {directory}")
            print("❇️ Scanning ... ")

            try:
                result = scanner.scan(
                    directory=str(directory),
                    reports_dir=str(reports_dir),
                    options=options,
                    tftool=tftool,
                )
                if result["status"] == "COMPLETE":
                    print(f"✅ Scan complete: {result['report_path']}")
                else:
                    print(f"❌ Scan failed: {result.get('error', 'Unknown error')}")
            except Exception as e:
                print(f"❌ Error scanning {directory}: {str(e)}")

        # Recursively scan subdirectories
        start_time = time.perf_counter()

        # Get list of subdirectories (excluding hidden directories)
        subdirs = [
            d
            for d in Path(directory).iterdir()
            if d.is_dir() and not d.name.startswith(".")
        ]

        for subdir in subdirs:
            print(f"📁 Checking directory: {subdir}")
            recursive_scan(
                directory=str(subdir),
                tool=tool,
                reports_dir=reports_dir,
                features_dir=features_dir,
                options=options,
                tftool=tftool,
            )

        finish_time = time.perf_counter()
        print(f"✨ Scan finished in {finish_time - start_time:.2f} seconds")

    except Exception as e:
        print(f"❌ Error during recursive scan: {str(e)}")
        raise

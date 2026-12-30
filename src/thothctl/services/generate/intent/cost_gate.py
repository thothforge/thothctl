"""Cost estimate and budget gate for generated infrastructure.

The estimate reuses ``check iac -type cost-analysis``: a Terraform plan JSON, or
CloudFormation templates (written by the author or produced by ``cdk synth``).
A budget turns the estimate into a violation, so the self-correction loop can ask
the model for a cheaper design. Without a budget the estimate is only reported.

Prices come from the static catalogs and offline estimates of the cost analyzer, so
treat the number as a size check, not a forecast.
"""

import logging
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import CostEstimate, Violation

logger = logging.getLogger(__name__)

TEMPLATE_SUFFIXES = (".yaml", ".yml", ".json")
SKIP_DIRS = {".git", "node_modules", ".terraform", "__pycache__"}
MAX_TOP_RESOURCES = 5


def parse_budget(value: Any) -> Optional[float]:
    """A positive number from config, CLI or environment, or None."""
    if value in (None, "", False):
        return None
    try:
        budget = float(value)
    except (TypeError, ValueError):
        logger.warning("Ignoring invalid cost budget: %r", value)
        return None
    return budget if budget > 0 else None


def _is_cfn_template(path: Path) -> bool:
    try:
        head = path.read_text(encoding="utf-8", errors="ignore")[:4000]
    except OSError:
        return False
    if "AWSTemplateFormatVersion" in head:
        return True
    return path.suffix == ".json" and '"Resources"' in head and '"Type"' in head


def find_templates(directory: str, project_type: str) -> List[Path]:
    """CloudFormation templates to price for a project type."""
    root = Path(directory)
    if project_type == "cdkv2":
        out = root / "cdk.out"
        return sorted(out.glob("*.template.json")) if out.is_dir() else []
    if project_type not in ("cloudformation", "sam"):
        return []
    found = []
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.is_file() and path.suffix in TEMPLATE_SUFFIXES and _is_cfn_template(path):
            found.append(path)
    return found


class GenerationCostGate:
    """Prices generated code and, when a budget is set, reports an overrun."""

    def __init__(self, max_monthly_cost: Any = None, region: str = "us-east-1"):
        self.budget = parse_budget(max_monthly_cost)
        self.region = region

    def evaluate(
        self,
        directory: str,
        project_type: str,
        plan_json: Optional[str] = None,
    ) -> "tuple[CostEstimate, List[Violation]]":
        """Return the estimate and any budget violation. Never raises."""
        try:
            estimate = self._estimate(directory, project_type, plan_json)
        except Exception as exc:  # noqa: BLE001 - cost must never break generation
            logger.warning("Cost estimation failed: %s", exc)
            estimate = CostEstimate(note=f"Cost estimation failed: {exc}")
        finally:
            if plan_json:
                shutil.rmtree(Path(plan_json).parent, ignore_errors=True)

        estimate.budget = self.budget
        violations: List[Violation] = []
        if estimate.over_budget:
            violations.append(
                Violation(
                    check_id="COST_BUDGET",
                    severity="HIGH",
                    resource="",
                    message=(
                        f"Estimated ${estimate.monthly:,.2f}/month exceeds the budget of "
                        f"${self.budget:,.2f}/month ({estimate.confidence} confidence, "
                        f"{estimate.source}). Costliest: {self._top_text(estimate)}"
                    ),
                    tool="cost",
                )
            )
        return estimate, violations

    # ── internals ───────────────────────────────────────────────────────────

    def _estimate(
        self, directory: str, project_type: str, plan_json: Optional[str]
    ) -> CostEstimate:
        from ...check.project.cost.cost_analyzer import CostAnalyzer

        # Offline: generation must not wait on the network, and the numbers are the same.
        analyzer = CostAnalyzer(region=self.region, offline=True)

        if plan_json and Path(plan_json).is_file():
            return self._summarize([analyzer.analyze_terraform_plan(plan_json)], "terraform plan")

        templates = find_templates(directory, project_type)
        if templates:
            source = "cdk synth" if project_type == "cdkv2" else "cloudformation template"
            analyses = [analyzer.analyze_cloudformation_template(str(t)) for t in templates]
            return self._summarize(analyses, source)

        return CostEstimate(note=self._why_not(project_type))

    @staticmethod
    def _why_not(project_type: str) -> str:
        if project_type in ("terraform", "terraform-terragrunt", "terragrunt"):
            return (
                "No estimate: Terraform cost needs a plan. Enable plan validation "
                "(--plan-validation) so the generated code can be planned and priced."
            )
        if project_type == "cdkv2":
            return "No estimate: no synthesized templates (cdk synth did not run or failed)."
        return "No estimate: nothing to price for this project type."

    @staticmethod
    def _summarize(analyses: List[Any], source: str) -> CostEstimate:
        monthly = 0.0
        priced = 0
        unpriced = 0
        providers: set = set()
        confidences: List[str] = []
        per_resource: Dict[str, Dict[str, Any]] = {}

        for analysis in analyses:
            monthly += analysis.total_monthly_cost
            unpriced += sum(1 for w in analysis.warnings if "No pricing data" in w or "Unsupported" in w)
            providers.update(analysis.analysis_metadata.get("providers", []))
            for cost in analysis.resource_costs:
                if cost.action.value == "delete":
                    continue
                priced += 1
                confidences.append(cost.confidence_level)
                per_resource[cost.resource_address] = {
                    "address": cost.resource_address,
                    "type": cost.resource_type,
                    "monthly": round(cost.monthly_cost, 2),
                }

        if not priced:
            return CostEstimate(
                source=source,
                resources_unpriced=unpriced,
                note="No generated resource has pricing data, so there is no estimate.",
            )

        # The estimate is only as good as its weakest priced resource.
        rank = {"low": 0, "medium": 1, "high": 2}
        confidence = min(confidences, key=lambda c: rank.get(c, 0))
        top = sorted(per_resource.values(), key=lambda r: r["monthly"], reverse=True)
        return CostEstimate(
            monthly=round(monthly, 2),
            annual=round(monthly * 12, 2),
            confidence=confidence,
            source=source,
            resources_priced=priced,
            resources_unpriced=unpriced,
            providers=sorted(providers) or ["AWS"],
            top_resources=top[:MAX_TOP_RESOURCES],
            note=(
                f"{unpriced} resource(s) have no pricing data and are not counted."
                if unpriced
                else ""
            ),
        )

    @staticmethod
    def _top_text(estimate: CostEstimate) -> str:
        parts = [f"{r['address']} (${r['monthly']:,.2f})" for r in estimate.top_resources[:3]]
        return ", ".join(parts) or "n/a"

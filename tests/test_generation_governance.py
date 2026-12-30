"""cdk-nag and cost gating in the intent-to-IaC validation loop."""

import json
import stat
from pathlib import Path

import pytest

from thothctl.services.generate.intent import cdk_nag
from thothctl.services.generate.intent.cost_gate import GenerationCostGate, find_templates
from thothctl.services.generate.intent.models import GeneratedFile, ValidationResult, Violation
from thothctl.services.generate.intent.validator import GenerationValidator

NAG_ERR = (
    "[Error at /AppStack/Bucket/Resource] AwsSolutions-S1: The S3 Bucket has server "
    "access logs disabled. The bucket should have server access logging enabled.\n"
    "[Warning at /AppStack/Fn/Resource] AwsSolutions-L1: The non-container Lambda "
    "function is not configured to use the latest runtime version.\n"
    "Found errors\n"
)
APP_WITH_NAG = (
    "import { Aspects } from 'aws-cdk-lib';\n"
    "import { AwsSolutionsChecks } from 'cdk-nag';\n"
    "Aspects.of(app).add(new AwsSolutionsChecks({ verbose: true }));\n"
)
APP_NO_NAG = "import * as cdk from 'aws-cdk-lib';\nconst app = new cdk.App();\n"

CFN = """AWSTemplateFormatVersion: '2010-09-09'
Resources:
  Server:
    Type: AWS::EC2::Instance
    Properties:
      InstanceType: m5.large
      ImageId: ami-123
  Bucket:
    Type: AWS::S3::Bucket
"""


def files(named):
    return [GeneratedFile(path=p, content=c) for p, c in named.items()]


def fake_cdk(tmp_path: Path, stderr: str, code: int) -> str:
    err = tmp_path / "cdk_err.txt"
    err.write_text(stderr)
    script = tmp_path / "cdk"
    script.write_text(f'#!/bin/sh\ncat "{err}" >&2\nexit {code}\n')
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return str(script)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("THOTH_CDK_NAG", raising=False)
    monkeypatch.delenv("THOTH_MAX_MONTHLY_COST", raising=False)


# ── cdk-nag: parsing and presence ───────────────────────────────────────────


def test_parse_findings_splits_errors_and_warnings():
    findings, rest = cdk_nag.parse_findings(NAG_ERR)
    assert [(f.check_id, f.severity) for f in findings] == [
        ("AwsSolutions-S1", "HIGH"),
        ("AwsSolutions-L1", "MEDIUM"),
    ]
    assert findings[0].resource == "/AppStack/Bucket/Resource"
    assert all(f.tool == "cdk-nag" for f in findings)
    assert cdk_nag.is_boilerplate(rest)


def test_other_rule_packs_are_parsed():
    text = "[Error at /S/R] HIPAA.Security-S3BucketLoggingEnabled: needs logging\n"
    assert cdk_nag.parse_findings(text)[0][0].check_id == "HIPAA.Security-S3BucketLoggingEnabled"


def test_real_synth_errors_are_not_boilerplate():
    _, rest = cdk_nag.parse_findings("bin/app.ts(3,1): error TS2304: Cannot find name 'x'\n")
    assert not cdk_nag.is_boilerplate(rest)


def test_nag_applied_detects_pack_in_generated_files(tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "app.ts").write_text(APP_WITH_NAG)
    assert cdk_nag.nag_applied(str(tmp_path))


def test_nag_import_without_a_pack_is_not_applied(tmp_path):
    (tmp_path / "app.ts").write_text("import { NagSuppressions } from 'cdk-nag';\n")
    assert not cdk_nag.nag_applied(str(tmp_path))


def test_nag_in_node_modules_does_not_count(tmp_path):
    nm = tmp_path / "node_modules" / "x"
    nm.mkdir(parents=True)
    (nm / "index.js").write_text(APP_WITH_NAG)
    assert not cdk_nag.nag_applied(str(tmp_path))


def test_mode_resolution(monkeypatch):
    assert cdk_nag.resolve_mode(None) == "required"
    assert cdk_nag.resolve_mode("WARN") == "warn"
    assert cdk_nag.resolve_mode("nonsense") == "required"
    monkeypatch.setenv("THOTH_CDK_NAG", "off")
    assert cdk_nag.resolve_mode(None) == "off"


# ── cdk-nag in the validator ────────────────────────────────────────────────


def validate_cdk(validator, named):
    return validator.validate(
        files(named), project_type="cdkv2", skip_checkov=True, skip_opa=True
    )


def test_cdk_without_nag_fails_by_default():
    result = validate_cdk(GenerationValidator(), {"lib/stack.ts": APP_NO_NAG})
    assert not result.passed
    missing = [v for v in result.violations if v.check_id == "CDK_NAG_MISSING"]
    assert missing and missing[0].severity == "HIGH" and missing[0].tool == "cdk-nag"


def test_cdk_with_nag_passes_presence_check():
    result = validate_cdk(GenerationValidator(), {"bin/app.ts": APP_WITH_NAG})
    assert result.passed
    assert not result.violations


def test_nag_may_come_from_the_existing_project(tmp_path):
    project = tmp_path / "proj"
    (project / "bin").mkdir(parents=True)
    (project / "bin" / "app.ts").write_text(APP_WITH_NAG)
    result = GenerationValidator().validate(
        files({"lib/stack.ts": APP_NO_NAG}),
        project_type="cdkv2",
        project_dir=str(project),
        skip_checkov=True,
        skip_opa=True,
    )
    assert result.passed


def test_warn_mode_does_not_block():
    result = validate_cdk(GenerationValidator(cdk_nag_mode="warn"), {"lib/stack.ts": APP_NO_NAG})
    assert result.passed
    assert result.violations[0].severity == "MEDIUM"


def test_off_mode_does_not_require_nag():
    result = validate_cdk(GenerationValidator(cdk_nag_mode="off"), {"lib/stack.ts": APP_NO_NAG})
    assert result.passed and not result.violations


def test_synth_findings_reach_the_correction_loop(tmp_path, monkeypatch):
    cdk = fake_cdk(tmp_path, NAG_ERR, 1)
    monkeypatch.setattr(GenerationValidator, "_find_tool", staticmethod(lambda names: cdk))
    result = validate_cdk(
        GenerationValidator(), {"cdk.json": "{}", "bin/app.ts": APP_WITH_NAG}
    )
    ids = [(v.check_id, v.severity) for v in result.violations]
    assert ("AwsSolutions-S1", "HIGH") in ids
    assert ("AwsSolutions-L1", "MEDIUM") in ids
    # The "Found errors" trailer must not become a second, generic violation.
    assert not any(v.check_id == "CDK_SYNTH" for v in result.violations)
    assert not result.passed
    prompt = result.format_for_ai()
    assert "CDK-NAG FINDINGS" in prompt and "AwsSolutions-S1" in prompt and "NagSuppressions" in prompt


def test_other_synth_errors_are_still_reported(tmp_path, monkeypatch):
    cdk = fake_cdk(tmp_path, "bin/app.ts(3,1): error TS2304: Cannot find name 'x'\n", 1)
    monkeypatch.setattr(GenerationValidator, "_find_tool", staticmethod(lambda names: cdk))
    result = validate_cdk(GenerationValidator(), {"cdk.json": "{}", "bin/app.ts": APP_WITH_NAG})
    assert any(v.check_id == "CDK_SYNTH" for v in result.violations)
    assert not result.passed


def test_clean_synth_with_nag_passes(tmp_path, monkeypatch):
    cdk = fake_cdk(tmp_path, "", 0)
    monkeypatch.setattr(GenerationValidator, "_find_tool", staticmethod(lambda names: cdk))
    assert validate_cdk(GenerationValidator(), {"cdk.json": "{}", "bin/app.ts": APP_WITH_NAG}).passed


def test_cdk_prompt_asks_for_nag():
    from thothctl.services.generate.intent.prompts import CDK_HINTS

    text = CDK_HINTS.format(language="typescript")
    assert "AwsSolutionsChecks" in text and "NagSuppressions" in text


# ── cost gate ───────────────────────────────────────────────────────────────


def cfn_dir(tmp_path):
    (tmp_path / "template.yaml").write_text(CFN)
    return str(tmp_path)


def test_templates_are_found_for_cloudformation_only(tmp_path):
    cfn_dir(tmp_path)
    (tmp_path / "notes.yaml").write_text("a: 1\n")
    assert [p.name for p in find_templates(str(tmp_path), "cloudformation")] == ["template.yaml"]
    assert find_templates(str(tmp_path), "terraform") == []


def test_cloudformation_estimate_and_top_resources(tmp_path):
    estimate, violations = GenerationCostGate().evaluate(cfn_dir(tmp_path), "cloudformation")
    assert estimate.estimated
    assert estimate.monthly > 70  # an m5.large alone is ~$70
    assert estimate.source == "cloudformation template"
    assert estimate.top_resources[0]["address"].startswith("Server")
    assert violations == []  # no budget set


def test_budget_exceeded_is_a_high_cost_violation(tmp_path):
    estimate, violations = GenerationCostGate(max_monthly_cost=10).evaluate(
        cfn_dir(tmp_path), "cloudformation"
    )
    assert estimate.over_budget
    assert len(violations) == 1
    v = violations[0]
    assert (v.check_id, v.severity, v.tool) == ("COST_BUDGET", "HIGH", "cost")
    assert "Server" in v.message and "$10.00" in v.message


def test_within_budget_has_no_violation(tmp_path):
    _, violations = GenerationCostGate(max_monthly_cost=100000).evaluate(
        cfn_dir(tmp_path), "cloudformation"
    )
    assert violations == []


def test_terraform_without_a_plan_explains_why(tmp_path):
    estimate, violations = GenerationCostGate(max_monthly_cost=1).evaluate(str(tmp_path), "terraform")
    assert not estimate.estimated
    assert "--plan-validation" in estimate.note
    assert violations == []  # no estimate, so nothing to gate


def test_terraform_plan_json_is_priced_and_removed(tmp_path):
    plan_dir = tmp_path / "planout"
    plan_dir.mkdir()
    plan = plan_dir / "plan.json"
    plan.write_text(
        json.dumps(
            {
                "resource_changes": [
                    {
                        "address": "aws_instance.web",
                        "type": "aws_instance",
                        "change": {"actions": ["create"], "after": {"instance_type": "m5.large"}},
                    }
                ],
                "planned_values": {"root_module": {}},
            }
        )
    )
    estimate, violations = GenerationCostGate(max_monthly_cost=5).evaluate(
        str(tmp_path), "terraform", str(plan)
    )
    assert estimate.source == "terraform plan" and estimate.monthly > 5
    assert violations and violations[0].check_id == "COST_BUDGET"
    assert not plan_dir.exists()  # the temporary plan output is cleaned up


def test_cdk_synth_output_is_priced(tmp_path):
    out = tmp_path / "cdk.out"
    out.mkdir()
    (out / "AppStack.template.json").write_text(
        json.dumps({"Resources": {"Db": {"Type": "AWS::EC2::Instance", "Properties": {"InstanceType": "m5.large"}}}})
    )
    estimate, _ = GenerationCostGate().evaluate(str(tmp_path), "cdkv2")
    assert estimate.estimated and estimate.source == "cdk synth"


def test_estimation_failure_never_breaks_generation(tmp_path, monkeypatch):
    def boom(self, *a, **k):
        raise RuntimeError("pricing exploded")

    monkeypatch.setattr(GenerationCostGate, "_estimate", boom)
    estimate, violations = GenerationCostGate(max_monthly_cost=1).evaluate(str(tmp_path), "cloudformation")
    assert not estimate.estimated and "pricing exploded" in estimate.note
    assert violations == []


@pytest.mark.parametrize("value,expected", [(None, None), ("", None), (0, None), (-5, None), ("abc", None), ("25", 25.0), (10, 10.0)])
def test_budget_parsing(value, expected):
    from thothctl.services.generate.intent.cost_gate import parse_budget

    assert parse_budget(value) == expected


# ── cost in the validator ───────────────────────────────────────────────────


def test_validator_reports_cost_and_fails_over_budget(tmp_path):
    validator = GenerationValidator(cost_config={"max_monthly_cost": 10})
    result = validator.validate(
        files({"template.yaml": CFN}), project_type="cloudformation", skip_checkov=True, skip_opa=True
    )
    assert result.cost and result.cost.over_budget
    assert not result.passed
    assert "COST BUDGET" in result.format_for_ai()


def test_validator_estimates_without_a_budget():
    result = GenerationValidator().validate(
        files({"template.yaml": CFN}), project_type="cloudformation", skip_checkov=True, skip_opa=True
    )
    assert result.cost.estimated and result.cost.budget is None
    assert result.passed


def test_cost_can_be_disabled_and_skipped():
    off = GenerationValidator(cost_config={"enabled": False}).validate(
        files({"template.yaml": CFN}), project_type="cloudformation", skip_checkov=True, skip_opa=True
    )
    assert off.cost is None
    skipped = GenerationValidator().validate(
        files({"template.yaml": CFN}), project_type="cloudformation",
        skip_checkov=True, skip_opa=True, skip_cost=True,
    )
    assert skipped.cost is None


def test_budget_from_environment(monkeypatch):
    monkeypatch.setenv("THOTH_MAX_MONTHLY_COST", "10")
    result = GenerationValidator().validate(
        files({"template.yaml": CFN}), project_type="cloudformation", skip_checkov=True, skip_opa=True
    )
    assert result.cost.over_budget


def test_cost_gate_never_uses_the_network(tmp_path, monkeypatch):
    import requests

    def no_network(*args, **kwargs):
        raise AssertionError("cost gate touched the network")

    monkeypatch.setattr(requests, "get", no_network)
    estimate, _ = GenerationCostGate().evaluate(cfn_dir(tmp_path), "cloudformation")
    assert estimate.estimated


# Output captured from the real CDK CLI (2.1142) with cdk-nag 2.36 on an S3 bucket.
REAL_CLI_OUTPUT = """\
ERROR AwsSolutions-S1: The S3 Bucket has server access logs disabled. The bucket should have server access logging enabled to provide detailed records for the requests that are made to the bucket. (Construct Annotations)
   AppStack/Bucket/Resource
   Rule Construct-Annotations::error-annotation

WARN AwsSolutions-L1: The non-container Lambda function is not configured to use the latest runtime version. (Construct Annotations)
   AppStack/Fn/Resource
   Rule Construct-Annotations::warning-annotation

Synthesis finished with errors
"""


def test_current_cli_format_is_parsed():
    findings, rest = cdk_nag.parse_findings(REAL_CLI_OUTPUT)
    assert [(f.check_id, f.severity, f.resource) for f in findings] == [
        ("AwsSolutions-S1", "HIGH", "AppStack/Bucket/Resource"),
        ("AwsSolutions-L1", "MEDIUM", "AppStack/Fn/Resource"),
    ]
    assert findings[0].message.startswith("The S3 Bucket has server access logs disabled")
    assert "(Construct Annotations)" not in findings[0].message
    assert cdk_nag.is_boilerplate(rest)


def test_current_cli_output_reaches_the_correction_loop(tmp_path, monkeypatch):
    cdk = fake_cdk(tmp_path, REAL_CLI_OUTPUT, 1)
    monkeypatch.setattr(GenerationValidator, "_find_tool", staticmethod(lambda names: cdk))
    result = validate_cdk(GenerationValidator(), {"cdk.json": "{}", "bin/app.ts": APP_WITH_NAG})
    assert ("AwsSolutions-S1", "HIGH") in [(v.check_id, v.severity) for v in result.violations]
    assert not any(v.check_id == "CDK_SYNTH" for v in result.violations)
    assert not result.passed


def test_unrelated_error_lines_are_not_swallowed_by_the_parser():
    findings, rest = cdk_nag.parse_findings("ERROR something unrelated\nbin/app.ts: error TS1\n")
    assert findings == [] and "TS1" in rest


@pytest.mark.skipif(
    not (__import__("shutil").which("tofu") or __import__("shutil").which("terraform")),
    reason="needs tofu or terraform",
)
def test_terraform_plan_json_is_exported_outside_the_workspace(tmp_path):
    import os
    import shutil

    from thothctl.services.generate.intent.plan_runner import PlanRunner

    (tmp_path / "main.tf").write_text('resource "terraform_data" "x" {\n  input = "hi"\n}\n')
    result = PlanRunner(project_type="terraform", tftool="tofu").run_per_stack(str(tmp_path))
    assert result.plan_succeeded and result.plan_json_path
    try:
        assert not result.plan_json_path.startswith(str(tmp_path))
        changes = json.loads(Path(result.plan_json_path).read_text())["resource_changes"]
        assert [c["address"] for c in changes] == ["terraform_data.x"]
        # Nothing the plan wrote may be left where Checkov scans.
        assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == ["main.tf"]
    finally:
        shutil.rmtree(os.path.dirname(result.plan_json_path), ignore_errors=True)

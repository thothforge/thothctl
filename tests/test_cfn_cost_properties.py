"""CloudFormation templates are priced from their real properties (not the defaults)."""

import pytest

from thothctl.services.check.project.cost.cost_analyzer import CostAnalyzer
from thothctl.services.check.project.cost.models.cfn_properties import (
    load_template,
    snake,
    to_terraform_attributes,
)


def analyze(tmp_path, body: str, name="t.yaml"):
    path = tmp_path / name
    path.write_text(body)
    return CostAnalyzer().analyze_cloudformation_template(str(path))


@pytest.mark.parametrize(
    "given,expected",
    [("InstanceType", "instance_type"), ("DBInstanceClass", "db_instance_class"),
     ("MultiAZ", "multi_az"), ("MemorySize", "memory_size"), ("Size", "size")],
)
def test_snake(given, expected):
    assert snake(given) == expected


def test_instance_type_is_read_not_defaulted(tmp_path):
    big = analyze(tmp_path, "Resources:\n  S:\n    Type: AWS::EC2::Instance\n    Properties:\n      InstanceType: m5.2xlarge\n")
    small = analyze(tmp_path, "Resources:\n  S:\n    Type: AWS::EC2::Instance\n    Properties:\n      InstanceType: t3.micro\n")
    assert big.total_monthly_cost > small.total_monthly_cost * 10


def test_short_form_intrinsics_load_and_parameters_resolve(tmp_path):
    result = analyze(
        tmp_path,
        "Parameters:\n  Size:\n    Type: String\n    Default: m5.large\n"
        "Resources:\n  S:\n    Type: AWS::EC2::Instance\n    Properties:\n"
        "      InstanceType: !Ref Size\n      ImageId: !Sub 'ami-${AWS::Region}'\n"
        "      SubnetId: !GetAtt Net.SubnetId\n",
    )
    assert result.total_monthly_cost == pytest.approx(70.1)
    assert not result.warnings


def test_rds_instance_class_alias(tmp_path):
    cheap = analyze(tmp_path, "Resources:\n  D:\n    Type: AWS::RDS::DBInstance\n    Properties:\n      DBInstanceClass: db.t3.micro\n      Engine: postgres\n")
    pricey = analyze(tmp_path, "Resources:\n  D:\n    Type: AWS::RDS::DBInstance\n    Properties:\n      DBInstanceClass: db.r5.xlarge\n      Engine: postgres\n")
    assert pricey.total_monthly_cost > cheap.total_monthly_cost * 5


def test_json_templates_still_load(tmp_path):
    result = analyze(
        tmp_path,
        '{"Resources": {"S": {"Type": "AWS::EC2::Instance", "Properties": {"InstanceType": "m5.large"}}}}',
        "t.json",
    )
    assert result.total_monthly_cost == pytest.approx(70.1)


def test_unresolvable_ref_is_left_as_is():
    attrs = to_terraform_attributes("aws_instance", {"InstanceType": {"Ref": "Unknown"}}, {})
    assert attrs["instance_type"] == {"Ref": "Unknown"}


def test_dynamodb_throughput_is_flattened():
    attrs = to_terraform_attributes(
        "aws_dynamodb_table",
        {"ProvisionedThroughput": {"ReadCapacityUnits": 5, "WriteCapacityUnits": 7}},
        {},
    )
    assert (attrs["read_capacity"], attrs["write_capacity"]) == (5, 7)


def test_non_mapping_template_is_empty(tmp_path):
    path = tmp_path / "x.yaml"
    path.write_text("- just\n- a list\n")
    assert load_template(str(path)) == {}

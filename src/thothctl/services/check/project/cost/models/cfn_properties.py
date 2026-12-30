"""Read CloudFormation templates for cost analysis.

Pricing providers read Terraform attribute names (``instance_type``). CloudFormation
properties are PascalCase and often hold intrinsic functions, so a template has to be
loaded tolerantly, parameter defaults substituted and the keys translated first.
"""

import re
from typing import Any, Dict

from ......utils.cfn_yaml import load_cfn_file

_FIRST = re.compile(r"(.)([A-Z][a-z]+)")
_SECOND = re.compile(r"([a-z0-9])([A-Z])")

# CloudFormation property -> Terraform attribute, where plain snake_case differs.
ALIASES: Dict[str, Dict[str, str]] = {
    "aws_db_instance": {"db_instance_class": "instance_class"},
    "aws_ebs_volume": {"volume_type": "type"},
    "aws_lb": {"type": "load_balancer_type"},
}


def load_template(path: str) -> Dict[str, Any]:
    """Load a CloudFormation template (JSON or YAML, with short-form functions)."""
    return load_cfn_file(path)


def parameter_defaults(template: Dict[str, Any]) -> Dict[str, Any]:
    params = template.get("Parameters") or {}
    return {
        name: spec["Default"]
        for name, spec in params.items()
        if isinstance(spec, dict) and "Default" in spec
    }


def substitute(value: Any, defaults: Dict[str, Any]) -> Any:
    """Replace ``{"Ref": Param}`` with the parameter's default, where there is one."""
    if isinstance(value, dict):
        if set(value) == {"Ref"} and value["Ref"] in defaults:
            return defaults[value["Ref"]]
        return {k: substitute(v, defaults) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(v, defaults) for v in value]
    return value


def snake(name: str) -> str:
    """``DBInstanceClass`` -> ``db_instance_class``, ``MultiAZ`` -> ``multi_az``."""
    return _SECOND.sub(r"\1_\2", _FIRST.sub(r"\1_\2", name)).lower()


def _is_intrinsic(value: Dict[Any, Any]) -> bool:
    """``{"Ref": ...}`` or ``{"Fn::Sub": ...}``: a function call, not a property bag."""
    if len(value) != 1:
        return False
    (key,) = value
    return isinstance(key, str) and (key == "Ref" or key.startswith("Fn::"))


def _snake_keys(value: Any) -> Any:
    if isinstance(value, dict):
        if _is_intrinsic(value):
            return {k: _snake_keys(v) for k, v in value.items()}
        return {snake(k) if isinstance(k, str) else k: _snake_keys(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_snake_keys(v) for v in value]
    return value


def to_terraform_attributes(
    terraform_type: str, properties: Dict[str, Any], defaults: Dict[str, Any]
) -> Dict[str, Any]:
    """Properties of a CloudFormation resource, named the way the pricing providers expect."""
    attrs = _snake_keys(substitute(properties or {}, defaults))
    for source, target in ALIASES.get(terraform_type, {}).items():
        if source in attrs:
            attrs.setdefault(target, attrs[source])

    # DynamoDB ProvisionedThroughput: {ReadCapacityUnits, WriteCapacityUnits}
    throughput = attrs.get("provisioned_throughput")
    if isinstance(throughput, dict):
        for source, target in (
            ("read_capacity_units", "read_capacity"),
            ("write_capacity_units", "write_capacity"),
        ):
            if source in throughput:
                attrs.setdefault(target, throughput[source])
    return attrs

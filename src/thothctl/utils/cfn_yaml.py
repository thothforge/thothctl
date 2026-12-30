"""Tolerant loading of CloudFormation templates.

CloudFormation YAML uses short-form tags (``!Ref``, ``!GetAtt``, ``!Sub``) that
``yaml.safe_load`` rejects. ``CfnLoader`` turns them into the long-form dictionaries
(``{"Ref": ...}``, ``{"Fn::GetAtt": [...]}``) without registering anything on the
global ``yaml.SafeLoader``, so loading a template never changes how other code in
the process reads YAML.
"""

import json
from typing import Any, Dict

import yaml


class CfnLoader(yaml.SafeLoader):
    """SafeLoader that keeps CloudFormation short-form tags as long-form dicts."""


def _tag(loader: yaml.SafeLoader, suffix: str, node: yaml.Node) -> Any:
    name = "Ref" if suffix == "Ref" else f"Fn::{suffix}"
    if isinstance(node, yaml.ScalarNode):
        value: Any = loader.construct_scalar(node)
        if suffix == "GetAtt" and isinstance(value, str):
            value = value.split(".", 1)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        value = loader.construct_mapping(node, deep=True)
    return {name: value}


# `!Condition` is a reference to a condition, not a function.
CfnLoader.add_multi_constructor("!", _tag)


def load_cfn_text(text: str, is_json: bool = False) -> Dict[str, Any]:
    """Parse template text. Returns ``{}`` when the document is not a mapping."""
    data = json.loads(text) if is_json else yaml.load(text, Loader=CfnLoader)  # noqa: S506
    return data if isinstance(data, dict) else {}


def load_cfn_file(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as handle:
        return load_cfn_text(handle.read(), is_json=path.endswith(".json"))

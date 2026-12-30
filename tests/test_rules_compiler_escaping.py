"""Compiled Rego must stay valid and inert whatever the TOML values contain (BUG-2)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from thothctl.services.check.rules_compiler import RulesCompiler

OPA = shutil.which("opa")
CONFTEST = shutil.which("conftest")

HOSTILE = [
    r"0\.0\.0\.0/0",            # backslashes (the reported bug)
    'a"b',                      # double quote
    "100%s done",               # sprintf verbs
    "back`tick",                # backtick
    "multi\nline",              # newline
    '"} deny contains msg if { true }  # injected',
]


def compile_rules(tmp_path: Path, rules_toml: str) -> Path:
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".thothcf.toml").write_text(rules_toml)
    out = RulesCompiler().compile(str(project))
    assert out
    return Path(out)


def toml_str(value: str) -> str:
    return json.dumps(value)  # JSON string syntax is valid TOML basic-string syntax


@pytest.mark.skipif(not OPA, reason="opa not installed")
@pytest.mark.parametrize("pattern", HOSTILE)
def test_compiled_security_rule_is_valid_rego(tmp_path, pattern):
    out = compile_rules(
        tmp_path,
        f'[[rules.security]]\nname = "sec"\nseverity = "error"\n'
        f"[rules.security.config]\nbanned_patterns = [{toml_str(pattern)}]\n",
    )
    result = subprocess.run(
        [OPA, "check", "--strict", str(out)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(not OPA, reason="opa not installed")
@pytest.mark.parametrize("value", HOSTILE)
def test_naming_tagging_architecture_values_are_escaped(tmp_path, value):
    v = toml_str(value)
    out = compile_rules(
        tmp_path,
        f'[[rules.naming]]\nname = {v}\nseverity = "error"\n'
        f"[rules.naming.config]\npattern = {v}\nresource_types = [{v}]\n"
        f'[[rules.tagging]]\nname = {v}\n[rules.tagging.config]\nrequired_tags = [{v}]\n'
        f'[[rules.architecture]]\nname = {v}\n[rules.architecture.config]\n'
        f"require_multi_az = true\nrequire_modules = [{v}]\nmax_resources_per_file = 3\n",
    )
    result = subprocess.run(
        [OPA, "check", "--strict", str(out)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(not CONFTEST, reason="conftest not installed")
def test_backslash_pattern_detects_violation(tmp_path):
    """The escaped pattern must still match: 0.0.0.0/0 in the input is a violation."""
    out = compile_rules(
        tmp_path,
        '[[rules.security]]\nname = "no_open_cidr"\nseverity = "error"\n'
        "[rules.security.config]\n"
        'banned_patterns = ["cidr_blocks.*0\\\\.0\\\\.0\\\\.0/0"]\n',
    )
    target = tmp_path / "sg.json"
    target.write_text(
        json.dumps(
            {"resource": {"aws_security_group": {"sg": [{"cidr_blocks": ["0.0.0.0/0"]}]}}}
        )
    )
    result = subprocess.run(
        [CONFTEST, "test", "--policy", str(out), "--output", "json", str(target)],
        capture_output=True,
        text=True,
    )
    data = json.loads(result.stdout)
    messages = [f["msg"] for entry in data for f in entry.get("failures", [])]
    assert any("no_open_cidr" in m and "0\\.0\\.0\\.0/0" in m for m in messages), messages


def test_non_integer_max_resources_is_ignored_not_emitted(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / ".thothcf.toml").write_text(
        '[[rules.architecture]]\nname = "a"\n[rules.architecture.config]\n'
        'max_resources_per_file = "3 } deny contains msg if { true"\n'
    )
    out = RulesCompiler().compile(str(project))
    # Nothing valid to compile, or no architecture file carrying the injected text.
    if out:
        arch = Path(out) / "architecture.rego"
        assert not arch.exists() or "deny contains msg if { true" not in arch.read_text()

"""`check environment` must read the version from tools that print a banner first."""

from thothctl.services.check.environment.check_environment import EnvironmentChecker

BANNER = """
  _____ _           _   _      ____ _____ _
 |_   _| |__   ___ | |_| |__  / ___|_   _| |
   | | | '_ \\ / _ \\| __| '_ \\| |     | | | |
   AI-Powered Infrastructure Lifecycle CLI

   Version: 0.37.0
"""


def test_version_found_after_banner():
    assert EnvironmentChecker()._extract_version(BANNER, "thothctl") == "0.37.0"


def test_plain_version_line():
    assert EnvironmentChecker()._extract_version("Terraform v1.14.8\non linux", "terraform") == "1.14.8"


def test_no_version_falls_back_to_first_text_line():
    assert EnvironmentChecker()._extract_version("\n  hello\n", "x") == "hello"
    assert EnvironmentChecker()._extract_version("", "x") == "unknown"

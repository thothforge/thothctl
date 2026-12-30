"""Install tool required for development using custom framework and opensource tools."""

import logging
import os
import subprocess
import sys

import inquirer
from colorama import Fore

from .install_k8s_tools import (
    BINARY_INSTALLERS,
    K8S_INSTALLERS,
    InstallError,
    install_k8s_tool,
    install_pinned_tool,
)
from ...check.environment.check_environment import (
    get_tool_version,
    get_tools_name,
    load_tools,
)


def check_result(result, tool, version=""):
    """
    Check result of installation.

    :param result:
    :param tool:
    :param version:
    :return:
    """
    if result == 0:
        print(
            f"{Fore.MAGENTA}✅   {tool} was installed successfully {version}{Fore.RESET}"
        )
    else:
        sys.exit(f"{Fore.RED}❌   Error Installing {tool} {version}{Fore.RESET}")


# Linux installation
def install_tfswich():
    """
    Install TFSwich.

    :return:
    """
    print(f"{Fore.MAGENTA}Installing TFSwitch latest Version {Fore.RESET}")
    _exit = os.system(
        "curl -L https://raw.githubusercontent.com/warrensbox/terraform-switcher/release/install.sh | sudo bash"
    )
    check_result(result=_exit, tool="tfswitch")

    command = "tfswitch --version"
    _exit = os.system(command)

    if _exit == 0:
        print(f"{Fore.MAGENTA}✅   TFSwitch was installed successfully {Fore.RESET}")
    else:
        sys.exit(f"{Fore.RED}❌   Error Installing TFSwitch {Fore.RESET}")


def install_terraform_linux(version):
    """
    Install terraform tool.

    :param version:
    :return:
    """
    print(f"{Fore.MAGENTA} Installing Terraform latest Version {Fore.RESET}")

    print(f"{Fore.MAGENTA}✅   Terraform already was installed {Fore.RESET}")
    print(f"{Fore.MAGENTA}✅   Changing to recommended version {Fore.RESET}")
    install_tfswich()

    # Create local bin directory and add to PATH
    os.system("mkdir -p $HOME/.local/bin")

    # Use tfswitch with custom bin directory
    command = f"tfswitch -b $HOME/.local/bin/terraform {version}"
    _exit = os.system(command)
    check_result(result=_exit, tool="Terraform", version=version)

    # Add ~/.local/bin to PATH if not already there
    os.system(
        'grep -q "$HOME/.local/bin" ~/.bashrc || echo "export PATH="$HOME/.local/bin:$PATH"" >> ~/.bashrc'
    )

    # Update PATH in current process
    local_bin = os.path.expanduser("~/.local/bin")
    if local_bin not in os.environ.get("PATH", ""):
        os.environ["PATH"] = f"{local_bin}:{os.environ.get('PATH', '')}"

    print(f"{Fore.MAGENTA}✅ Terraform is now available in your PATH{Fore.RESET}")

    os.system(
        "mkdir -p $HOME/.terraform.d/plugin-cache && echo 'plugin_cache_dir   = \"$HOME/.terraform.d/plugin-cache\"' > ~/.terraformrc"
    )


def install_terragrunt(version):
    """
    Install terragrunt.

    :param version:
    :return:
    """
    print(f"{Fore.MAGENTA}Installing terragrunt {version}{Fore.RESET}")
    _exit = os.system(
        f"wget https://github.com/gruntwork-io/terragrunt/releases/download/v{version}/terragrunt_linux_amd64 -q \
     && sudo mv terragrunt_linux_amd64 /usr/local/bin/terragrunt \
     && sudo chmod +x /usr/local/bin/terragrunt"
    )

    check_result(result=_exit, tool="Terragrunt", version=version)


def install_tfsec(version):
    """
    Install tfsec tool.

    :param version:
    :return:
    """
    print(f"{Fore.MAGENTA}Installing Tfsec {version}{Fore.RESET}")
    _exit = os.system(
        f"wget https://github.com/aquasecurity/tfsec/releases/download/v{version}/tfsec-linux-amd64 \
      && sudo mv tfsec-linux-amd64 /usr/local/bin/tfsec \
      && sudo chmod +x /usr/local/bin/tfsec \
      && tfsec --version"
    )

    check_result(result=_exit, tool="tfsec", version=version)


def install_terraform_docs(version):
    """
    Install terraform docs.

    :param version:
    :return:
    """
    print(f"{Fore.MAGENTA}Installing Terraform-docs {version}{Fore.RESET}")
    _exit = os.system(
        f"curl -sSLo ./terraform-docs.tar.gz https://terraform-docs.io/dl/v{version}/terraform-docs-v{version}-Linux-amd64.tar.gz \
    && tar -xzf terraform-docs.tar.gz \
    && rm -rf terraform-docs.tar.gz \
    && chmod +x terraform-docs \
    && sudo mv terraform-docs /usr/local/bin/terraform-docs  && terraform-docs --version "
    )

    check_result(result=_exit, tool="Terraform-docs", version=version)


def install_terramate(version):
    """
    Install terrramate tool.

    :param version:
    :return:
    """
    print(f"{Fore.MAGENTA}Installing Terramate {version}{Fore.RESET}")
    _exit = os.system(
        f"wget https://github.com/mineiros-io/terramate/releases/download/v{version}/terramate_{version}_linux_x86_64.tar.gz \
      && tar -xzf terramate_{version}_linux_x86_64.tar.gz \
      && rm -rf terramate_{version}_linux_x86_64.tar.gz \
      && sudo mv terramate /usr/local/bin/terramate \
      && sudo chmod +x /usr/local/bin/terramate \
      && terramate --version"
    )

    check_result(result=_exit, tool="Terramate", version=version)


def install_trivy(version):
    """
    Install trivy tool.

    :param version:
    :return:
    """
    print(f"{Fore.MAGENTA}Installing Trivy {version}{Fore.RESET}")

    _exit = os.system(
        "curl -sfL https://raw.githubusercontent.com/aquasecurity/trivy/main/contrib/install.sh | sudo  sh -s -- -b /usr/local/bin \
        && trivy --version"
    )

    if _exit == 0:
        print(
            f"{Fore.MAGENTA}✅ trivy was installed successfully {version}{Fore.RESET}"
        )
    else:
        print(
            "Please Run -> curl -sfL https://raw.githubusercontent.com/aquasecurity/trivy/main/contrib/install.sh | sudo sh -s -- -b /usr/local/bin "
        )
        sys.exit(f"{Fore.RED}❌   Error Installing trivy {version}{Fore.RESET}")


def install_snyk():
    """
    Install snyk tool.

    :return:
    """
    print(f"{Fore.MAGENTA}Installing snyk {Fore.RESET}")
    _exit = os.system(
        "sudo curl --compressed https://static.snyk.io/cli/latest/snyk-linux -o snyk && sudo chmod +x ./snyk \
         && sudo mv ./snyk /usr/local/bin/ "
    )

    check_result(result=_exit, tool="snyk")


def install_pre_commit(version):
    """Install precommit tool.

    :param version:
    :return:
    """
    print(f"{Fore.MAGENTA}Installing pre-commit {version}{Fore.RESET}")
    _exit = os.system(
        f'pip3 install --no-cache-dir --upgrade "pre-commit=={version}" --break-system-packages'
    )

    check_result(result=_exit, tool="pre-commit", version=version)


def install_tflint():
    """Install tflint tool.

    The upstream ``install_linux.sh`` script was removed from the repository,
    so the previous ``curl | bash`` approach piped a GitHub "404: Not Found"
    page into bash (producing ``bash: line 1: 404:: command not found``).

    Instead, download the latest release archive directly and install the
    binary, matching the method documented in the tflint README. ``curl -fL``
    fails on HTTP errors so a 404 surfaces as a real error instead of being
    executed, and ``set -euo pipefail`` aborts the pipeline on any failure.
    """
    print(f"{Fore.MAGENTA}Installing tflint {Fore.RESET}")

    # Map Python machine arch to tflint release asset suffix.
    machine = os.uname().machine.lower()
    arch = "arm64" if machine in ("aarch64", "arm64") else "amd64"
    asset = f"tflint_linux_{arch}.zip"
    url = (
        "https://github.com/terraform-linters/tflint/releases/latest/download/"
        f"{asset}"
    )

    # Passed as a single argv element to bash -c, so there is no outer shell
    # re-parsing and no nested-quote fragility. Cleanup is explicit (no trap).
    script = (
        "set -eu; "
        'tmp="$(mktemp -d)"; '
        f'curl -fsSL -o "$tmp/{asset}" "{url}" '
        f'&& unzip -o "$tmp/{asset}" -d "$tmp" >/dev/null '
        '&& sudo install -c -m 0755 "$tmp/tflint" /usr/local/bin/tflint; '
        'rc=$?; rm -rf "$tmp"; exit $rc'
    )
    result = subprocess.run(["bash", "-c", script])

    check_result(
        result=result.returncode,
        tool="tflint",
    )


def install_terraform_compliance(version):
    """Install terraform-compliance tool.

    :param version:
    :return:
    """
    print(f"{Fore.MAGENTA}Installing terraform-compliance {version}{Fore.RESET}")
    _exit = os.system(
        f'pip3 install --no-cache-dir --upgrade "terraform-compliance=={version}" --break-system-packages'
    )

    check_result(result=_exit, tool="terraform-compliance", version=version)


def install_commitizen(version):
    """
    Install commitizen tool.

    :param version:
    :return:
    """
    print(f"{Fore.MAGENTA}Installing commitizen {version}{Fore.RESET}")
    _exit = os.system(
        f'pip3 install --no-cache-dir --upgrade "commitizen=={version}" --break-system-packages'
    )

    check_result(result=_exit, tool="commitizen", version=version)


# install open tofu
def install_open_tofu():
    """
    Install open tofu.

    :return:
    """
    print(f"{Fore.MAGENTA}Installing open tofu {Fore.RESET}")

    _exit = os.system(
        # Download the installer script:
        "curl --proto '=https' --tlsv1.2 -fsSL https://get.opentofu.org/install-opentofu.sh -o install-opentofu.sh"
        "&& chmod +x install-opentofu.sh "
        "&& ./install-opentofu.sh --install-method deb"
        " && rm install-opentofu.sh"
    )

    check_result(
        result=_exit,
        tool="tofu",
    )


def install_pipx():
    """Install pipx."""
    print(f"{Fore.MAGENTA}Installing pipx {Fore.RESET}")

    _exit = os.system(
        "python3 -m pip3 install pipx && python3 -m pipx ensurepath --break-system-packages"
    )

    check_result(
        result=_exit,
        tool="pipx",
    )


def install_uv(version):
    """Install uv package manager."""
    print(f"{Fore.MAGENTA}Installing uv {version}{Fore.RESET}")

    _exit = os.system(f"curl -LsSf https://astral.sh/uv/{version}/install.sh | sh")

    check_result(result=_exit, tool="uv", version=version)


def install_thothctl():
    """Install thothctl using pipx with --force flag."""
    print(f"{Fore.MAGENTA}Installing thothctl {Fore.RESET}")

    _exit = os.system("pipx install thothctl --force")

    check_result(result=_exit, tool="thothctl")


def install_kiro_cli():
    """Install Kiro CLI using the official installer."""
    print(f"{Fore.MAGENTA}Installing Kiro CLI {Fore.RESET}")

    _exit = os.system("curl -fsSL https://cli.kiro.dev/install | bash")

    check_result(result=_exit, tool="Kiro CLI")


def install_opa():
    """Install OPA (Open Policy Agent) latest version."""
    print(f"{Fore.MAGENTA}Installing OPA{Fore.RESET}")
    _exit = os.system(
        "sudo curl -L -o /usr/local/bin/opa https://openpolicyagent.org/downloads/latest/opa_linux_amd64_static "
        "&& sudo chmod 755 /usr/local/bin/opa "
        "&& opa version"
    )
    check_result(result=_exit, tool="opa")


def install_conftest():
    """Install Conftest (OPA-based config testing) latest version."""
    print(f"{Fore.MAGENTA}Installing Conftest{Fore.RESET}")
    _exit = os.system(
        "LATEST=$(curl -s https://api.github.com/repos/open-policy-agent/conftest/releases/latest | grep tag_name | cut -d '\"' -f 4 | sed 's/v//') "
        "&& curl -L -o /tmp/conftest.tar.gz https://github.com/open-policy-agent/conftest/releases/download/v${LATEST}/conftest_${LATEST}_Linux_x86_64.tar.gz "
        "&& sudo tar xzf /tmp/conftest.tar.gz -C /usr/local/bin conftest "
        "&& rm /tmp/conftest.tar.gz "
        "&& conftest --version"
    )
    check_result(result=_exit, tool="conftest")


def install_aws_cdk():
    """Install AWS CDK CLI via npm (requires Node.js)."""
    print(f"{Fore.MAGENTA}Installing AWS CDK CLI{Fore.RESET}")
    _exit = os.system("npm install -g aws-cdk && cdk --version")
    check_result(result=_exit, tool="aws-cdk")


def install_aidlc_rules(target_dir: str = ".") -> bool:
    """Install AI-DLC workflow rules for Kiro from GitHub releases.

    Uses native Python (requests + zipfile) — no curl/unzip binary dependencies.

    :param target_dir: Project root directory (where .kiro/ lives)
    :return: True if installed successfully
    """
    import io
    import shutil
    import tempfile
    import zipfile
    from pathlib import Path

    import requests

    print(f"{Fore.MAGENTA}Installing AI-DLC workflow rules...{Fore.RESET}")

    api_url = "https://api.github.com/repos/awslabs/aidlc-workflows/releases/latest"

    try:
        # Get latest release info
        response = requests.get(api_url, timeout=30)
        response.raise_for_status()
        release_data = response.json()

        # Find the zip asset
        zip_url = None
        for asset in release_data.get("assets", []):
            if asset["name"].endswith(".zip"):
                zip_url = asset["browser_download_url"]
                break

        if not zip_url:
            # Fallback: use zipball_url from the release
            zip_url = release_data.get("zipball_url")

        if not zip_url:
            print(
                f"{Fore.RED}❌ No downloadable asset found in latest release{Fore.RESET}"
            )
            return False

        # Download zip
        print(
            f"{Fore.MAGENTA}  Downloading from {release_data.get('tag_name', 'latest')}...{Fore.RESET}"
        )
        zip_response = requests.get(zip_url, timeout=60, allow_redirects=True)
        zip_response.raise_for_status()

        # Extract to temp directory
        with tempfile.TemporaryDirectory() as tmpdir:
            with zipfile.ZipFile(io.BytesIO(zip_response.content)) as zf:
                zf.extractall(tmpdir)

            # Find the aidlc-rules directory (may be nested)
            tmp_path = Path(tmpdir)
            rules_dir = None
            for candidate in tmp_path.rglob("aidlc-rules"):
                if candidate.is_dir():
                    rules_dir = candidate
                    break

            if not rules_dir:
                # Try alternate structure: look for aws-aidlc-rules directly
                for candidate in tmp_path.rglob("aws-aidlc-rules"):
                    if candidate.is_dir():
                        rules_dir = candidate.parent
                        break

            if not rules_dir:
                print(
                    f"{Fore.RED}❌ Could not find aidlc-rules in release archive{Fore.RESET}"
                )
                return False

            # Copy rules to .kiro/steering/
            target_path = Path(target_dir)
            steering_dir = target_path / ".kiro" / "steering"
            steering_dir.mkdir(parents=True, exist_ok=True)

            # Copy aws-aidlc-rules to steering
            src_rules = rules_dir / "aws-aidlc-rules"
            if src_rules.exists():
                dst_rules = steering_dir / "aws-aidlc-rules"
                if dst_rules.exists():
                    shutil.rmtree(dst_rules)
                shutil.copytree(src_rules, dst_rules)
                print(
                    f"{Fore.GREEN}  ✅ Copied aws-aidlc-rules → .kiro/steering/{Fore.RESET}"
                )

            # Copy aws-aidlc-rule-details to .kiro/
            src_details = rules_dir / "aws-aidlc-rule-details"
            if src_details.exists():
                dst_details = target_path / ".kiro" / "aws-aidlc-rule-details"
                if dst_details.exists():
                    shutil.rmtree(dst_details)
                shutil.copytree(src_details, dst_details)
                print(
                    f"{Fore.GREEN}  ✅ Copied aws-aidlc-rule-details → .kiro/{Fore.RESET}"
                )

        version = release_data.get("tag_name", "latest")
        print(f"{Fore.GREEN}✅ AI-DLC rules installed ({version}){Fore.RESET}")
        return True

    except requests.RequestException as e:
        print(f"{Fore.RED}❌ Failed to download AI-DLC rules: {e}{Fore.RESET}")
        return False
    except (zipfile.BadZipFile, OSError) as e:
        print(f"{Fore.RED}❌ Failed to extract AI-DLC rules: {e}{Fore.RESET}")
        return False


def install_tool(
    tool_name,
    versions,
    version=None,
):
    tool_installers = {
        "pipx": install_pipx,
        "tfswitch": install_tfswich,
        "terraform": lambda: install_terraform_linux(version=versions["terraform"]),
        "terragrunt": lambda: install_terragrunt(version=versions["terragrunt"]),
        "terraform-docs": lambda: install_terraform_docs(
            version=versions["terraform-docs"]
        ),
        "terramate": lambda: install_terramate(version=versions["terramate"]),
        "pre-commit": lambda: install_pre_commit(version=versions["pre-commit"]),
        "terraform-compliance": lambda: install_terraform_compliance(
            version=versions["terraform-compliance"]
        ),
        "tflint": lambda: install_pinned_tool("tflint", versions["tflint"]),
        "commitizen": lambda: install_commitizen(version=versions["commitizen"]),
        "open-tofu": install_open_tofu,
        "thothctl": install_thothctl,
        "kiro-cli": install_kiro_cli,
        "trivy": lambda: install_trivy(version=versions["trivy"]),
        "snyk": lambda: install_pinned_tool("snyk", versions["snyk"]),
        "tofu": install_open_tofu,
        "uv": lambda: install_uv(version=versions["uv"]),
        "opa": lambda: install_pinned_tool("opa", versions["opa"]),
        "conftest": lambda: install_pinned_tool("conftest", versions["conftest"]),
        "aws-cdk": install_aws_cdk,
    }
    # Kubernetes tools: verified release downloads, no sudo.
    for k8s_tool in K8S_INSTALLERS:
        tool_installers[k8s_tool] = (
            lambda name=k8s_tool: install_k8s_tool(name, versions[name])
        )

    if tool_name in tool_installers:
        installer_func = tool_installers[tool_name]
        if version:
            installer_func(version)
        else:
            installer_func()


def install_selected_tools(names, selected_tools, versions):
    """
    Install selected tools.

    :param versions:
    :param selected_tools:
    :param names:

    :return:
    """
    if selected_tools:
        for tn in names:
            if tn in selected_tools:
                install_tool(tool_name=tn, versions=versions)
    else:
        print(f"{Fore.RED}No tools selected!{Fore.RESET}")


def bootstrap_env(so):
    """
    Bootstrap environment.

    Installing tools for dev tasks.
    :param so:
    :return:
    """
    tools = load_tools()
    versions = get_tool_version(tools)
    # ask list of tool to install or upgrade according to recommended version using inquirer library

    # Define the list of choices
    names = get_tools_name(tools)
    names.append("All")
    choices = names

    # Create the checkbox question
    questions = [
        inquirer.Checkbox(
            "tools",
            message="Select tools to install or upgrade",
            choices=choices,
            carousel=True,
        )
    ]

    # Prompt the user with the checkbox question
    answers = inquirer.prompt(questions)

    # Access the selected tools
    selected_tools = answers["tools"]
    print(f"{Fore.MAGENTA}You selected: {', '.join(selected_tools)}")

    print(f"Installing tools {Fore.RESET}")

    if so == "Linux/Debian":
        os.chdir("/tmp")
        if selected_tools == ["All"]:
            install_pipx()
            install_tfswich()
            install_terraform_linux(versions["terraform"])
            install_terragrunt(version=versions["terragrunt"])
            install_terraform_docs(version=versions["terraform-docs"])
            install_terramate(version=versions["terramate"])
            install_pre_commit(version=versions["pre-commit"])
            install_terraform_compliance(version=versions["terraform-compliance"])
            install_pinned_tool("tflint", versions["tflint"])
            install_commitizen(version=versions["commitizen"])
            install_open_tofu()
            install_trivy(version=versions["trivy"])
            install_pinned_tool("snyk", versions["snyk"])
            install_uv(version=versions["uv"])
            install_pinned_tool("opa", versions["opa"])
            install_pinned_tool("conftest", versions["conftest"])
            for k8s_tool in K8S_INSTALLERS:
                install_k8s_tool(k8s_tool, versions[k8s_tool])
        else:
            logging.debug(f"{names} vs {selected_tools}")
            install_selected_tools(
                names=names, selected_tools=selected_tools, versions=versions
            )

    else:
        sys.exit(
            f"{Fore.RED}❌   Error Installing Tools the  {so} is not supported. Use manual method.{Fore.RESET}"
        )

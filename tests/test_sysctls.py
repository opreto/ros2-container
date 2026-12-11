"""extra.sysctls: emitted only in overlays whose container has its own network namespace."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from ros2_container import config, context, outputs

RMEM = {"net.core.rmem_default": 26214400, "net.core.rmem_max": 26214400}


def generate(tmp_path: Path, overrides: dict) -> dict[str, dict]:
    """Render a project from `overrides` (merged over defaults.yaml); return the parsed compose files by name."""
    cfg_file = tmp_path / config.DEFAULT_CONFIG_NAME
    cfg_file.write_text(json.dumps(overrides))  # JSON is valid YAML
    ctx = context.build(config.load([str(cfg_file)]))
    files = outputs.render(outputs.OUTPUTS, ctx)
    return {f.path.name: YAML(typ="safe").load(f.content) for f in files if f.path.name.startswith("compose.")}


def service(compose: dict) -> dict:
    return compose["services"][context.SERVICE]


def test_default_has_no_sysctls(tmp_path):
    for name, compose in generate(tmp_path, {}).items():
        assert "sysctls" not in service(compose), name


def test_sysctls_only_in_own_network_namespace(tmp_path):
    composes = generate(tmp_path, {"extra": {"sysctls": RMEM}})
    expected = {k: str(v) for k, v in RMEM.items()}
    assert service(composes["compose.vnc.yml"])["sysctls"] == expected
    assert service(composes["compose.wslg.yml"])["sysctls"] == expected
    # Linux variants default to network_mode: host, where Docker refuses net.* sysctls.
    assert service(composes["compose.linux.yml"])["network_mode"] == "host"
    for name in ("compose.yml", "compose.linux.yml", "compose.nvidia.yml"):
        assert "sysctls" not in service(composes[name]), name


@pytest.mark.parametrize("mode", [None, "bridge", "my_network"])
def test_linux_sysctls_without_host_network(tmp_path, mode):
    composes = generate(tmp_path, {"extra": {"sysctls": RMEM}, "host": {"network_mode": mode}})
    assert service(composes["compose.linux.yml"])["sysctls"] == {k: str(v) for k, v in RMEM.items()}


@pytest.mark.parametrize("mode", ["host", "container:other", "service:other"])
def test_linux_no_sysctls_with_shared_network(tmp_path, mode):
    composes = generate(tmp_path, {"extra": {"sysctls": RMEM}, "host": {"network_mode": mode}})
    assert "sysctls" not in service(composes["compose.linux.yml"])


@pytest.mark.parametrize(
    "sysctls, message",
    [
        ({"kernel.shmmax": 1}, "not a net.* sysctl"),
        ({"net.core.rmem_max": [1]}, "must be a number or string"),
        ({"net.core.rmem_max": True}, "must be a number or string"),
        ([1], "must be a map"),
    ],
)
def test_invalid_sysctls(tmp_path, sysctls, message):
    with pytest.raises(config.ConfigError, match=message):
        generate(tmp_path, {"extra": {"sysctls": sysctls}})


def test_scaffold_lists_sysctls():
    starter = config.scaffold(config.REPO_DIR / "examples" / "lyrical.yaml", "demo", "Demo")
    data = YAML(typ="safe").load(starter)
    assert data["extra"]["sysctls"] == {}
    assert "#   sysctls: {net.core.rmem_default: 26214400" in starter

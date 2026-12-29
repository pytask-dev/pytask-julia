from __future__ import annotations

import json
import textwrap
import tomllib
import warnings
from pathlib import Path
from typing import Any
from typing import cast

import pytest
from pytask import ExitCode
from pytask import PytaskWarning
from pytask import build
from pytask import cli


def test_marker_is_configured(tmp_path):
    session = build(paths=tmp_path)
    assert "julia" in session.config["markers"]


def test_defaults_are_available_under_canonical_keys_and_view(tmp_path):
    session = build(paths=tmp_path)
    config = cast("Any", session.config)
    view = config.for_plugin("julia")
    expected = {
        "julia_serializer": "json",
        "julia_suffix": "",
        "julia_options": None,
        "julia_project": None,
    }
    for option, value in expected.items():
        key = f"plugins.julia.{option}"
        assert config[key] == value
        assert view.get_value(option) == value
        assert config.get_config_value(key).origin.layer == "default"


def test_canonical_plugin_config_is_loaded_without_deprecation_warning(tmp_path):
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask.plugins.julia]
            julia_serializer = "yaml"
            julia_suffix = ".yaml"
            julia_options = ["--threads", 2]
            julia_project = "environment"
            """
        ),
        encoding="utf-8",
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error", PytaskWarning)
        session = build(paths=tmp_path)

    expected_project = tmp_path.joinpath("environment").resolve()
    expected = {
        "julia_serializer": "yaml",
        "julia_suffix": ".yaml",
        "julia_options": ["--threads", "2"],
        "julia_project": expected_project,
    }
    config = cast("Any", session.config)
    view = config.for_plugin("julia")
    for option, value in expected.items():
        key = f"plugins.julia.{option}"
        assert config[key] == value
        assert view.get_value(option) == value
        assert config.get_config_value(key).origin.layer == "file"


def test_legacy_flat_keys_warn_and_mirror_into_legacy_dict(tmp_path):
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask]
            julia_serializer = "json"
            julia_suffix = ".json"
            julia_options = ["--threads", 2]
            julia_project = "environment"
            """
        ),
        encoding="utf-8",
    )

    with pytest.warns(PytaskWarning) as records:
        session = build(paths=tmp_path)

    messages = [str(record.message) for record in records]
    expected = {
        "julia_serializer": "json",
        "julia_suffix": ".json",
        "julia_options": ["--threads", "2"],
        "julia_project": tmp_path.joinpath("environment").resolve(),
    }
    for option, value in expected.items():
        assert any(f"plugins.julia.{option}" in message for message in messages), (
            messages
        )
        assert session.config[f"plugins.julia.{option}"] == value
        assert session.config[option] == value


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("julia_serializer", '"unknown"'),
        ("julia_options", '"--threads 2"'),
    ],
)
def test_invalid_values_fail_configuration(tmp_path, runner, key, value):
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            f"""
            [tool.pytask.plugins.julia]
            {key} = {value}
            """
        ),
        encoding="utf-8",
    )

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.CONFIGURATION_FAILED
    assert f"plugins.julia.{key}" in result.output


def test_describe_julia_plugin_options(runner):
    result = runner.invoke(
        cli,
        ["config", "describe", "--plugin", "julia", "--format", "json"],
    )

    assert result.exit_code == ExitCode.OK, result.output
    options = {option["key"]: option for option in json.loads(result.output)["options"]}
    assert set(options) == {
        "plugins.julia.julia_serializer",
        "plugins.julia.julia_suffix",
        "plugins.julia.julia_options",
        "plugins.julia.julia_project",
    }
    for option in options.values():
        assert option["commands"] == ["*"]
        assert option["plugin"] == "julia"
        assert option["aliases"] == [option["key"].rsplit(".", 1)[1]]
    assert options["plugins.julia.julia_serializer"]["default"] == "json"
    assert options["plugins.julia.julia_suffix"]["default"] == ""
    assert options["plugins.julia.julia_options"]["default"] is None
    assert options["plugins.julia.julia_project"]["default"] is None


def test_override_canonical_option(runner):
    result = runner.invoke(
        cli,
        [
            "config",
            "show",
            "plugins.julia.julia_serializer",
            "-O",
            "plugins.julia.julia_serializer=yaml",
            "--format",
            "json",
        ],
    )

    assert result.exit_code == ExitCode.OK, result.output
    entries = json.loads(result.output)["values"]
    assert [entry["key"] for entry in entries] == ["plugins.julia.julia_serializer"]
    assert entries[0]["value"] == "yaml"
    assert entries[0]["origin"].startswith("override:")


def test_config_migrate_moves_legacy_keys_into_plugin_table(tmp_path, runner):
    path = tmp_path.joinpath("pyproject.toml")
    path.write_text(
        textwrap.dedent(
            """
            [tool.pytask.ini_options]
            julia_serializer = "json"
            julia_suffix = ".json"
            julia_options = ["--threads", 2]
            julia_project = "."
            """
        ),
        encoding="utf-8",
    )

    result = runner.invoke(cli, ["config", "migrate", "-c", str(path)])

    assert result.exit_code == ExitCode.OK, result.output
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    pytask = data["tool"]["pytask"]
    assert "ini_options" not in pytask
    assert pytask["plugins"]["julia"] == {
        "julia_serializer": "json",
        "julia_suffix": ".json",
        "julia_options": ["--threads", 2],
        "julia_project": ".",
    }

    second = runner.invoke(cli, ["config", "migrate", "-c", str(path)])
    assert second.exit_code == ExitCode.OK, second.output
    assert "Nothing to migrate." in second.output


def test_relative_project_path_resolves_from_project_root(tmp_path):
    config_dir = tmp_path.joinpath("project")
    config_dir.mkdir()
    config_dir.joinpath("pyproject.toml").write_text(
        '[tool.pytask.plugins.julia]\njulia_project = "environment"\n',
        encoding="utf-8",
    )
    session = build(paths=config_dir)
    expected = config_dir.joinpath("environment").resolve()
    config = cast("Any", session.config)
    assert config["plugins.julia.julia_project"] == expected
    assert config.for_plugin("julia").get_value("julia_project") == expected
    assert isinstance(config["plugins.julia.julia_project"], Path)

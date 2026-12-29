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
from pytask import LegacyConfigDict
from pytask import OptionKey
from pytask import PytaskWarning
from pytask import build
from pytask import cli

import pytask_julia.config as julia_config


def test_marker_is_configured(tmp_path):
    session = build(paths=tmp_path)
    assert "julia" in session.config["markers"]


def test_defaults_are_available_under_canonical_keys_and_view(tmp_path):
    session = build(paths=tmp_path)
    config = cast("LegacyConfigDict", session.config)
    view = config.for_plugin("julia")
    expected = {
        "serializer": "json",
        "suffix": "",
        "options": None,
        "project": None,
    }
    for option, value in expected.items():
        key = f"plugins.julia.{option}"
        assert config[key] == value
        assert view.get_value(option) == value
        assert config.get_config_value(key).origin.layer == "default"

    handle = OptionKey("serializer", namespace="julia")
    assert handle == "plugins.julia.serializer"
    assert view.get_value(handle) == "json"


def test_canonical_plugin_config_is_loaded_without_deprecation_warning(tmp_path):
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask.plugins.julia]
            serializer = "yaml"
            suffix = ".yaml"
            options = ["--threads", 2]
            project = "environment"
            """
        ),
        encoding="utf-8",
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error", PytaskWarning)
        session = build(paths=tmp_path)

    expected_project = tmp_path.joinpath("environment").resolve()
    expected = {
        "serializer": "yaml",
        "suffix": ".yaml",
        "options": ["--threads", "2"],
        "project": expected_project,
    }
    config = cast("LegacyConfigDict", session.config)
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
        "serializer": "json",
        "suffix": ".json",
        "options": ["--threads", "2"],
        "project": tmp_path.joinpath("environment").resolve(),
    }
    for option, value in expected.items():
        canonical = f"plugins.julia.{option}"
        legacy = f"julia_{option}"
        assert any(canonical in message for message in messages), messages
        assert session.config[canonical] == value
        assert session.config[legacy] == value


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("serializer", '"unknown"'),
        ("options", '"--threads 2"'),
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
        "plugins.julia.serializer",
        "plugins.julia.suffix",
        "plugins.julia.options",
        "plugins.julia.project",
    }
    for option in options.values():
        assert option["commands"] == ["*"]
        assert option["plugin"] == "julia"
        assert option["aliases"] == [f"julia_{option['key'].rsplit('.', 1)[1]}"]
    assert options["plugins.julia.serializer"]["default"] == "json"
    assert options["plugins.julia.suffix"]["default"] == ""
    assert options["plugins.julia.options"]["default"] is None
    assert options["plugins.julia.project"]["default"] is None


def test_override_canonical_option(runner):
    result = runner.invoke(
        cli,
        [
            "config",
            "show",
            "plugins.julia.serializer",
            "-O",
            "plugins.julia.serializer=yaml",
            "--format",
            "json",
        ],
    )

    assert result.exit_code == ExitCode.OK, result.output
    entries = json.loads(result.output)["values"]
    assert [entry["key"] for entry in entries] == ["plugins.julia.serializer"]
    assert entries[0]["value"] == "yaml"
    assert entries[0]["origin"].startswith("override:")


def test_programmatic_canonical_and_legacy_values(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("error", PytaskWarning)
        session = build(
            paths=tmp_path,
            **{
                "plugins.julia.suffix": ".custom",
                "plugins.julia.options": ["--threads", 2],
            },
        )

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.julia.suffix"] == ".custom"
    assert session.config["plugins.julia.options"] == ["--threads", "2"]

    with pytest.warns(PytaskWarning, match="plugins.julia.suffix"):
        legacy_session = build(paths=tmp_path, julia_suffix=".legacy")

    assert legacy_session.exit_code == ExitCode.OK
    assert legacy_session.config["plugins.julia.suffix"] == ".legacy"
    assert legacy_session.config["julia_suffix"] == ".legacy"


def test_options_are_converted_once(tmp_path, monkeypatch):
    calls: list[tuple[Any, str]] = []
    convert = julia_config._parse_value_or_whitespace_option  # noqa: SLF001

    def counting_converter(value: Any, layer: str) -> list[str] | None:
        calls.append((value, layer))
        return convert(value, layer)

    monkeypatch.setattr(
        julia_config, "_parse_value_or_whitespace_option", counting_converter
    )
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask.plugins.julia]
            options = ["--threads", 2]
            """
        ),
        encoding="utf-8",
    )

    session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.julia.options"] == ["--threads", "2"]
    assert len(calls) == 1


def test_parse_config_does_not_rewrite_project(tmp_path):
    config = LegacyConfigDict({"markers": {}, "root": tmp_path})
    project = Path("relative-project")
    config["plugins.julia.project"] = project

    julia_config.pytask_parse_config(config)

    assert config["markers"]["julia"] == "Tasks which are executed with Julia."
    assert config["plugins.julia.project"] == project
    assert not config["plugins.julia.project"].is_absolute()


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
        "serializer": "json",
        "suffix": ".json",
        "options": ["--threads", 2],
        "project": ".",
    }

    second = runner.invoke(cli, ["config", "migrate", "-c", str(path)])
    assert second.exit_code == ExitCode.OK, second.output
    assert "Nothing to migrate." in second.output


def test_relative_project_path_resolves_from_project_root(tmp_path):
    config_dir = tmp_path.joinpath("project")
    config_dir.mkdir()
    config_dir.joinpath("pyproject.toml").write_text(
        '[tool.pytask.plugins.julia]\nproject = "environment"\n',
        encoding="utf-8",
    )
    session = build(paths=config_dir)
    expected = config_dir.joinpath("environment").resolve()
    config = cast("LegacyConfigDict", session.config)
    assert config["plugins.julia.project"] == expected
    assert config.for_plugin("julia").get_value("project") == expected
    assert isinstance(config["plugins.julia.project"], Path)

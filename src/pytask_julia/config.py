"""Configure pytask."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pytask import hookimpl

from pytask_julia.serialization import SERIALIZERS
from pytask_julia.shared import parse_relative_path


@hookimpl
def pytask_config_schema(schema: Any) -> None:
    """Register typed configuration options for pytask-julia."""
    schema.add_option(
        "plugins.julia.julia_serializer",
        default="json",
        type=str,
        converter=_parse_serializer,
        help="Default serializer for arguments passed to Julia scripts.",
        commands=("*",),
        aliases=("julia_serializer",),
        plugin="julia",
    )
    schema.add_option(
        "plugins.julia.julia_suffix",
        default="",
        type=str,
        help="Default file suffix for serialized arguments.",
        commands=("*",),
        aliases=("julia_suffix",),
        plugin="julia",
    )
    schema.add_option(
        "plugins.julia.julia_options",
        default=None,
        type=list,
        converter=_parse_value_or_whitespace_option,
        help="Default command line options passed to Julia for all tasks.",
        commands=("*",),
        aliases=("julia_options",),
        plugin="julia",
    )
    schema.add_option(
        "plugins.julia.julia_project",
        default=None,
        type=Path,
        path_base=True,
        help="Default Julia project directory used for all tasks.",
        commands=("*",),
        aliases=("julia_project",),
        plugin="julia",
    )


@hookimpl
def pytask_parse_config(config: Any) -> None:
    """Register the julia marker and resolve runtime configuration."""
    config["markers"]["julia"] = "Tasks which are executed with Julia."
    view = config.for_plugin("julia")
    config["julia_serializer"] = view.get_value("julia_serializer")
    config["julia_suffix"] = view.get_value("julia_suffix")
    config["julia_options"] = view.get_value("julia_options")
    project = view.get_value("julia_project")
    if project is not None:
        project = parse_relative_path(project, config["root"])
    config["julia_project"] = project


def _parse_serializer(value: Any, _layer: str) -> str:
    """Validate that the configured serializer is available."""
    if not isinstance(value, str) or value not in SERIALIZERS:
        msg = f"'julia_serializer' is {value} and not one of {list(SERIALIZERS)}."
        raise ValueError(msg)
    return value


def _parse_value_or_whitespace_option(value: Any, _layer: str) -> list[str] | None:
    """Parse option which can hold a single value or values separated by new lines."""
    if value is None:
        return None
    if isinstance(value, list):
        return list(map(str, value))
    msg = f"'julia_options' is {value} and not a list."
    raise ValueError(msg)

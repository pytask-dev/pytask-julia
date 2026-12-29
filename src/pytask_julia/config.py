"""Configure pytask."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pytask import ConfigSchema
from pytask import LegacyConfigDict
from pytask import OptionKey
from pytask import hookimpl

from pytask_julia.serialization import SERIALIZERS

SERIALIZER: OptionKey[str] = OptionKey("serializer", namespace="julia")
SUFFIX: OptionKey[str] = OptionKey("suffix", namespace="julia")
OPTIONS: OptionKey[list[str] | None] = OptionKey("options", namespace="julia")
PROJECT: OptionKey[Path | None] = OptionKey("project", namespace="julia")


@hookimpl
def pytask_config_schema(schema: ConfigSchema) -> None:
    """Register typed configuration options for pytask-julia."""
    plugin_schema = schema.for_plugin("julia")
    plugin_schema.add_option(
        "serializer",
        default="json",
        type=str,
        converter=_parse_serializer,
        help="Default serializer for arguments passed to Julia scripts.",
        aliases=("julia_serializer",),
    )
    plugin_schema.add_option(
        "suffix",
        default="",
        type=str,
        help="Default file suffix for serialized arguments.",
        aliases=("julia_suffix",),
    )
    plugin_schema.add_option(
        "options",
        default=None,
        type=list,
        converter=_parse_value_or_whitespace_option,
        help="Default command line options passed to Julia for all tasks.",
        aliases=("julia_options",),
    )
    plugin_schema.add_option(
        "project",
        default=None,
        type=Path,
        converter=_parse_project_path,
        path_base=True,
        help="Default Julia project directory used for all tasks.",
        aliases=("julia_project",),
    )


@hookimpl
def pytask_parse_config(config: LegacyConfigDict) -> None:
    """Register the julia marker."""
    config["markers"]["julia"] = "Tasks which are executed with Julia."


def _parse_serializer(value: Any, _layer: str) -> str:
    """Validate that the configured serializer is available."""
    if not isinstance(value, str) or value not in SERIALIZERS:
        msg = (
            f"'plugins.julia.serializer' is {value} and not one of {list(SERIALIZERS)}."
        )
        raise ValueError(msg)
    return value


def _parse_value_or_whitespace_option(value: Any, _layer: str) -> list[str] | None:
    """Parse option which can hold a single value or values separated by new lines."""
    if value is None:
        return None
    if isinstance(value, list):
        return list(map(str, value))
    msg = f"'plugins.julia.options' is {value} and not a list."
    raise ValueError(msg)


def _parse_project_path(value: Any, layer: str) -> Path | None:
    """Convert the configured project directory to a resolved absolute path."""
    if value is None:
        return None
    path = Path(value)
    if layer == "file" or path.is_absolute():
        return path.resolve()
    # Relative non-file values are resolved against the project root when read.
    return path

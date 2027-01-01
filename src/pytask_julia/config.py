"""Configure pytask."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pytask import Config
from pytask import ConfigSchema
from pytask import Option
from pytask import hookimpl

from pytask_julia.serialization import SERIALIZERS


def _parse_serializer(value: Any) -> str:
    """Validate that the configured serializer is available."""
    if not isinstance(value, str) or value not in SERIALIZERS:
        msg = (
            f"'plugins.julia.serializer' is {value} and not one of {list(SERIALIZERS)}."
        )
        raise ValueError(msg)
    return value


def _convert_options(value: Any) -> list[str] | None:
    """Normalize command-line arguments for Julia."""
    if value is None:
        return None
    if isinstance(value, list):
        for index, item in enumerate(value):
            if not isinstance(item, (str, int, float)):
                msg = f"Expected a string or number at index {index}."
                raise TypeError(msg)
        return list(map(str, value))
    msg = f"'plugins.julia.options' is {value} and not a list."
    raise ValueError(msg)


def _parse_project_path(value: Any) -> Path | None:
    """Convert the configured project directory to a resolved absolute path."""
    if value is None:
        return None
    path = Path(value)
    if path.is_absolute():
        return path.resolve()
    # Relative non-file values are resolved against the project root when read.
    # File values are made absolute by the resolver via resolve_path=True.
    return path


SERIALIZER = Option[str](
    "plugins.julia.serializer",
    default="json",
    converter=_parse_serializer,
    help="Default serializer for arguments passed to Julia scripts.",
    deprecated_aliases=("julia_serializer",),
)
SUFFIX = Option[str](
    "plugins.julia.suffix",
    default="",
    help="Default file suffix for serialized arguments.",
    deprecated_aliases=("julia_suffix",),
)
OPTIONS = Option[list[str] | None](
    "plugins.julia.options",
    default=None,
    converter=_convert_options,
    help="Default command line options passed to Julia for all tasks.",
    deprecated_aliases=("julia_options",),
)
PROJECT = Option[Path | None](
    "plugins.julia.project",
    default=None,
    converter=_parse_project_path,
    resolve_path=True,
    help="Default Julia project directory used for all tasks.",
    deprecated_aliases=("julia_project",),
)


@hookimpl
def pytask_register_config_options(schema: ConfigSchema) -> None:
    """Register typed configuration options for pytask-julia."""
    schema.register(SERIALIZER, SUFFIX, OPTIONS, PROJECT)


@hookimpl
def pytask_parse_config(config: Config) -> None:
    """Register the julia marker."""
    config["markers"]["julia"] = "Tasks which are executed with Julia."

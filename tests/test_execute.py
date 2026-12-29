from __future__ import annotations

import logging
import os
import shlex
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import cast

import pytask
import pytest
from pytask import ExitCode
from pytask import Mark
from pytask import Task
from pytask import build
from pytask import cli

from pytask_julia.collect import run_jl_script
from pytask_julia.execute import pytask_execute_task_setup
from tests.conftest import ROOT
from tests.conftest import needs_julia
from tests.conftest import parametrize_parse_code_serializer_suffix

console = getattr(pytask, "console", None)

_CONSOLE_WIDTH = 80
_WIDE_CONSOLE_WIDTH = 160


def test_run_jl_script_logs_command_at_info(tmp_path, monkeypatch, caplog, capsys):
    calls = []

    def fake_run(cmd, *, check=False):
        calls.append((cmd, check))

    monkeypatch.setattr("pytask_julia.collect.subprocess.run", fake_run)
    script = tmp_path / "script.jl"
    serialized = tmp_path / "serialized.json"
    options = ["--label", "two words", "--note", 'quoted "text"']

    with caplog.at_level(logging.INFO, logger="pytask_julia.collect"):
        run_jl_script(script, options, serialized, ["--project=example"])

    expected_cmd = [
        "julia",
        *options,
        "--project=example",
        "--",
        str(script),
        str(serialized),
    ]
    assert calls == [(expected_cmd, True)]
    records = [r for r in caplog.records if r.name == "pytask_julia.collect"]
    assert len(records) == 1
    assert records[0].levelno == logging.INFO
    assert records[0].getMessage() == "Executing " + shlex.join(expected_cmd) + "."
    assert "'two words'" in shlex.join(expected_cmd)
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_run_jl_script_raises_runtime_error_on_subprocess_failure(
    tmp_path, monkeypatch, capsys
):
    script = tmp_path / "script.jl"
    serialized = tmp_path / "serialized.json"
    options = ["--label", "two words", "--note", 'quoted "text"']
    expected_cmd = [
        "julia",
        *options,
        "--",
        str(script),
        str(serialized),
    ]
    exit_code = 7
    failure = subprocess.CalledProcessError(
        exit_code, expected_cmd, output="captured output", stderr="captured error"
    )

    def fake_run(cmd, *, check=False):
        assert check is True
        assert cmd == expected_cmd
        raise failure

    monkeypatch.setattr("pytask_julia.collect.subprocess.run", fake_run)

    with pytest.raises(RuntimeError) as exc_info:
        run_jl_script(script, options, serialized, [])

    message = str(exc_info.value)
    assert message == (
        f"script.jl failed with exit code 7.\n\nCommand:\n{shlex.join(expected_cmd)}"
    )
    assert "'two words'" in message
    assert exc_info.value.__cause__ is failure
    assert failure.cmd is expected_cmd
    assert failure.returncode == exit_code
    assert failure.stdout == "captured output"
    assert failure.stderr == "captured error"
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def _write_failing_julia_task(project, options=("--wrong-flag",)):
    project.mkdir(parents=True, exist_ok=True)
    task_source = f"""
    import pytask
    from pathlib import Path

    @pytask.mark.julia(
        script=Path("script.jl"),
        options={options!r},
        serializer="json",
        suffix=".json",
    )
    def task_run_jl_script(produces=Path("out.txt")):
        pass
    """
    project.joinpath("task_example.py").write_text(textwrap.dedent(task_source))
    project.joinpath("script.jl").touch()


def _mock_failing_julia_subprocess(monkeypatch, *, stderr_marker=None):
    def fake_run(cmd, *, check=False):
        assert check is True
        if stderr_marker is not None:
            sys.stderr.write(stderr_marker + "\n")
            sys.stderr.flush()
        raise subprocess.CalledProcessError(2, cmd)

    monkeypatch.setattr(
        "pytask_julia.execute.shutil.which",
        lambda x: "julia",  # noqa: ARG005
    )
    monkeypatch.setattr("pytask_julia.collect.subprocess.run", fake_run)


def _make_long_project_path(tmp_path):
    project = tmp_path
    for part in (
        "workspace",
        "plugin-cli-diagnostics",
        "deeply-nested-fixture-project",
        "with-a-very-long-directory-name",
        "and-another-very-long-directory-name",
    ):
        project = project / part
    assert len(project.as_posix()) > _WIDE_CONSOLE_WIDTH
    return project


def _has_tb_option():
    build_command = cli.commands.get("build")
    return build_command is not None and any(
        param.name == "tb" for param in build_command.params
    )


def test_run_jl_script_failure_reports_context_and_cause_in_cli(
    runner, tmp_path, monkeypatch
):
    _write_failing_julia_task(tmp_path)
    _mock_failing_julia_subprocess(monkeypatch)

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.FAILED
    assert "exit code 2" in result.output
    assert "CalledProcessError" in result.output
    assert "--wrong-flag" in result.output


@pytest.mark.skipif(not _has_tb_option(), reason="pytask does not support --tb.")
def test_run_jl_script_failure_preserves_cause_w_tb_native(
    runner, tmp_path, monkeypatch
):
    _write_failing_julia_task(tmp_path)
    _mock_failing_julia_subprocess(monkeypatch)

    result = runner.invoke(cli, [tmp_path.as_posix(), "--tb=native"])

    assert result.exit_code == ExitCode.FAILED
    assert "exit code 2" in result.output
    assert "CalledProcessError" in result.output
    assert "--wrong-flag" in result.output


@pytest.mark.skipif(
    not _has_tb_option() or console is None, reason="pytask does not support --tb."
)
@pytest.mark.parametrize("console_width", [_CONSOLE_WIDTH, _WIDE_CONSOLE_WIDTH])
def test_run_jl_script_failure_w_tb_line_hides_command_and_capture(
    runner, tmp_path, monkeypatch, console_width
):
    monkeypatch.setattr(console, "width", console_width)
    project = _make_long_project_path(tmp_path)
    options = ("--label", "two words")
    _write_failing_julia_task(project, options)
    marker = "JULIA_STDERR_MARKER_LINE_MODE"
    _mock_failing_julia_subprocess(monkeypatch, stderr_marker=marker)

    result = runner.invoke(cli, [project.as_posix(), "--tb=line"])

    assert result.exit_code == ExitCode.FAILED
    failure_lines = [
        line for line in result.output.splitlines() if "RuntimeError:" in line
    ]
    assert len(failure_lines) == 1
    failure_line = failure_lines[0]
    assert "script.jl" in failure_line
    assert "failed with exit code 2." in failure_line
    assert "Command:" not in result.output
    assert "julia --" not in result.output
    assert "--label" not in result.output
    assert "two words" not in result.output
    assert str(project / "script.jl") not in result.output
    assert (project / "script.jl").as_posix() not in result.output
    assert "Captured" not in result.output
    assert marker not in result.output
    assert "Executing" not in result.output


@pytest.mark.skipif(
    not _has_tb_option() or console is None, reason="pytask does not support --tb."
)
def test_run_jl_script_failure_w_tb_auto_shows_command_and_capture(
    runner, tmp_path, monkeypatch
):
    monkeypatch.setattr(console, "width", _CONSOLE_WIDTH)
    options = ("--label", "two words")
    _write_failing_julia_task(tmp_path, options)
    marker = "JULIA_STDERR_MARKER_AUTO_MODE"
    _mock_failing_julia_subprocess(monkeypatch, stderr_marker=marker)

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.FAILED
    assert (
        "script.jl failed with exit code 2.\n\nCommand:\njulia --label 'two words' --"
        in result.output
    )
    (serialized,) = (tmp_path / ".pytask" / "pytask-julia").glob("*.json")
    expected_command = shlex.join(
        ["julia", *options, "--", str(tmp_path / "script.jl"), str(serialized)]
    )
    assert "".join(expected_command.split()) in "".join(result.output.split())
    assert "CalledProcessError" in result.output
    assert "Captured stderr" in result.output
    assert marker in result.output
    assert "Executing julia" not in " ".join(result.output.split())
    assert "Captured log" not in result.output


def test_pytask_execute_task_setup_missing_julia(monkeypatch):
    """Make sure that the task setup raises errors."""
    # Act like julia is installed since we do not test this.
    monkeypatch.setattr(
        "pytask_julia.execute.shutil.which",
        lambda x: None,  # noqa: ARG005
    )
    task = Task(
        base_name="example",
        path=Path(),
        function=lambda: None,
        markers=[Mark("julia", (), {})],
    )
    with pytest.raises(RuntimeError, match="julia is needed"):
        pytask_execute_task_setup(task)


@needs_julia
@parametrize_parse_code_serializer_suffix
@pytest.mark.parametrize(
    "depends_on",
    ['Path("in_1.txt")', '[Path("in_1.txt"), Path("in_2.txt")]'],
)
def test_run_jl_script(  # noqa: PLR0913, PLR0917
    runner,
    tmp_path,
    parse_config_code,
    serializer,
    suffix,
    depends_on,
):
    task_source = f"""
    import pytask
    from pathlib import Path

    @pytask.mark.julia(
        script="script.jl",
        serializer="{serializer}",
        suffix="{suffix}",
        project="{ROOT.as_posix()}",
    )
    def task_run_jl_script(
        depends_on={depends_on},
        produces=Path("out.txt"),
    ):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))
    tmp_path.joinpath("in_1.txt").touch()
    tmp_path.joinpath("in_2.txt").touch()

    julia_script = f"""
    {parse_config_code}
    if length(config["depends_on"]) > 0
    else
        throw(DomainError("No dependencies"))
    end
    write(
        config["produces"],
        "Crying helps me to slow down and obsess over the weight of life's problems."
    )
    """
    tmp_path.joinpath("script.jl").write_text(textwrap.dedent(julia_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").exists()


@needs_julia
@parametrize_parse_code_serializer_suffix
def test_run_jl_script_w_task_decorator(
    runner, tmp_path, parse_config_code, serializer, suffix
):
    task_source = f"""
    import pytask
    from pytask import task
    from pathlib import Path

    @task
    @pytask.mark.julia(
        script="script.jl",
        serializer="{serializer}",
        suffix="{suffix}",
        project="{ROOT.as_posix()}"
    )
    def run_jl_script(produces=Path("out.txt")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    julia_script = f"""
    {parse_config_code}
    write(
        config["produces"],
        "Crying helps me to slow down and obsess over the weight of life's problems."
    )
    """
    tmp_path.joinpath("script.jl").write_text(textwrap.dedent(julia_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").exists()


@needs_julia
@parametrize_parse_code_serializer_suffix
def test_raise_error_if_julia_is_not_found(
    tmp_path,
    monkeypatch,
    parse_config_code,
    serializer,
    suffix,
):
    task_source = f"""
    import pytask
    from pytask import task
    from pathlib import Path

    @pytask.mark.julia(
        script="script.jl",
        serializer="{serializer}",
        suffix="{suffix}",
        project="{ROOT.as_posix()}",
    )
    def task_run_jl_script(produces=Path("out.txt")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    julia_script = f"""
    {parse_config_code}
    write(
        config["produces"],
        "What's going to happen? What does the future hold?"
    )
    """
    tmp_path.joinpath("script.jl").write_text(textwrap.dedent(julia_script))

    # Hide julia if available.
    monkeypatch.setattr(
        "pytask_julia.execute.shutil.which",
        lambda x: None,  # noqa: ARG005
    )

    session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.FAILED
    execution_reports = cast("list", session.execution_reports)
    assert isinstance(execution_reports[0].exc_info[1], RuntimeError)


@needs_julia
@parametrize_parse_code_serializer_suffix
def test_run_jl_script_w_wrong_cmd_option(
    runner,
    tmp_path,
    parse_config_code,
    serializer,
    suffix,
):
    task_source = f"""
    import pytask
    from pathlib import Path

    @pytask.mark.julia(
        script="script.jl",
        options=("--wrong-flag"),
        serializer="{serializer}",
        suffix="{suffix}",
        project="{ROOT.as_posix()}",
    )
    def task_run_jl_script(produces=Path("out.txt")):
        pass

    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    julia_script = f"""
    {parse_config_code}
    write(config["produces"], "So, so you think you can tell heaven from hell?")
    """
    tmp_path.joinpath("script.jl").write_text(textwrap.dedent(julia_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.FAILED
    assert "--wrong-flag" in result.output


@needs_julia
@pytest.mark.parametrize("n_threads", [2, 3])
@parametrize_parse_code_serializer_suffix
def test_check_passing_cmd_line_options(  # noqa: PLR0913, PLR0917
    runner,
    tmp_path,
    n_threads,
    parse_config_code,
    serializer,
    suffix,
):
    task_source = f"""
    import pytask
    from pathlib import Path

    @pytask.mark.julia(
        script="script.jl",
        options=("--threads", "{n_threads}"),
        serializer="{serializer}",
        suffix="{suffix}",
        project="{ROOT.as_posix()}"
    )
    def task_run_jl_script(produces=Path("out.txt")):
        pass

    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    julia_script = f"""
    {parse_config_code}
    write(config["produces"], "A heart that's full up like a landfill.")
    @assert Threads.nthreads() == {n_threads}
    """
    tmp_path.joinpath("script.jl").write_text(textwrap.dedent(julia_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK


@needs_julia
@pytest.mark.xfail(
    condition=sys.platform == "win32" and os.environ.get("CI") == "true",
    reason="Test folder and repo are on different drives causing relpath to fail.",
)
@parametrize_parse_code_serializer_suffix
@pytest.mark.parametrize("path", [ROOT, "relative_from_config"])
def test_run_jl_script_w_environment_in_config(  # noqa: PLR0913, PLR0917
    runner,
    tmp_path,
    parse_config_code,
    serializer,
    suffix,
    path,
):
    task_source = f"""
    import pytask
    from pathlib import Path

    @pytask.mark.julia(
        script="script.jl",
        serializer="{serializer}",
        suffix="{suffix}",
    )
    def task_run_jl_script(produces=Path("out.txt")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    julia_script = f"""
    {parse_config_code}
    write(
        config["produces"],
        "Crying helps me to slow down and obsess over the weight of life's problems."
    )
    """
    tmp_path.joinpath("script.jl").write_text(textwrap.dedent(julia_script))

    path_in_config = (
        path.as_posix()
        if isinstance(path, Path)
        else Path(os.path.relpath(ROOT, tmp_path)).as_posix()
    )
    tmp_path.joinpath("pyproject.toml").write_text(
        f"[tool.pytask.ini_options]\njulia_project='{path_in_config}'"
    )

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").exists()


@needs_julia
@pytest.mark.xfail(
    condition=sys.platform == "win32" and os.environ.get("CI") == "true",
    reason="Test folder and repo are on different drives causing relpath to fail.",
)
@parametrize_parse_code_serializer_suffix
def test_run_jl_script_w_environment_relative_to_task(
    runner,
    tmp_path,
    parse_config_code,
    serializer,
    suffix,
):
    project_in_task = Path(os.path.relpath(ROOT, tmp_path)).as_posix()

    task_source = f"""
    import pytask
    from pathlib import Path

    @pytask.mark.julia(
        script="script.jl",
        serializer="{serializer}",
        suffix="{suffix}",
        project="{project_in_task}",
    )
    def task_run_jl_script(produces=Path("out.txt")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    julia_script = f"""
    {parse_config_code}
    write(
        config["produces"],
        "Crying helps me to slow down and obsess over the weight of life's problems."
    )
    """
    tmp_path.joinpath("script.jl").write_text(textwrap.dedent(julia_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").exists()


@needs_julia
def test_run_jl_script_w_custom_serializer(runner, tmp_path):
    task_source = f"""
    import pytask
    from pathlib import Path
    import json

    @pytask.mark.julia(
        script="script.jl",
        serializer=json.dumps,
        project="{ROOT.as_posix()}",
    )
    def task_run_jl_script(produces=Path("out.txt")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    julia_script = """
    import JSON; config = JSON.parse(read(ARGS[1], String))
    write(
        config["produces"],
        "Crying helps me to slow down and obsess over the weight of life's problems."
    )
    """
    tmp_path.joinpath("script.jl").write_text(textwrap.dedent(julia_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").exists()


@needs_julia
def test_run_jl_script_fails_w_multiple_markers(runner, tmp_path):
    task_source = """
    import pytask
    from pathlib import Path

    @pytask.mark.julia(script="script.jl")
    @pytask.mark.julia(script="script.jl")
    def task_run_jl_script(produces=Path("out.txt")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))
    tmp_path.joinpath("script.jl").touch()

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.COLLECTION_FAILED
    assert "has multiple @pytask.mark.julia marks" in result.output

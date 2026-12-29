from __future__ import annotations

import logging
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import cast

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


def test_run_jl_script_logs_command_at_info(tmp_path, monkeypatch, caplog, capsys):
    calls = []

    def fake_run(cmd, *, check=False):
        calls.append((cmd, check))

    monkeypatch.setattr("pytask_julia.collect.subprocess.run", fake_run)
    script = tmp_path / "script.jl"
    serialized = tmp_path / "serialized.json"

    with caplog.at_level(logging.INFO, logger="pytask_julia.collect"):
        run_jl_script(script, ["--threads", "2"], serialized, ["--project=example"])

    expected_cmd = [
        "julia",
        "--threads",
        "2",
        "--project=example",
        "--",
        str(script),
        str(serialized),
    ]
    assert calls == [(expected_cmd, True)]
    records = [r for r in caplog.records if r.name == "pytask_julia.collect"]
    assert len(records) == 1
    assert records[0].levelno == logging.INFO
    assert records[0].getMessage() == "Executing " + " ".join(expected_cmd) + "."
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_run_jl_script_raises_runtime_error_on_subprocess_failure(
    tmp_path, monkeypatch
):
    script = tmp_path / "script.jl"
    serialized = tmp_path / "serialized.json"
    expected_cmd = [
        "julia",
        "--wrong-flag",
        "--",
        str(script),
        str(serialized),
    ]
    exit_code = 7
    failure = subprocess.CalledProcessError(exit_code, expected_cmd)

    def fake_run(cmd, *, check=False):
        assert check is True
        assert cmd == expected_cmd
        raise failure

    monkeypatch.setattr("pytask_julia.collect.subprocess.run", fake_run)

    with pytest.raises(RuntimeError) as exc_info:
        run_jl_script(script, ["--wrong-flag"], serialized, [])

    message = str(exc_info.value)
    assert str(script) in message
    assert "exit code 7" in message
    assert exc_info.value.__cause__ is failure
    assert failure.cmd == expected_cmd
    assert failure.returncode == exit_code


def _write_failing_julia_task(tmp_path):
    task_source = """
    import pytask
    from pathlib import Path

    @pytask.mark.julia(
        script=Path("script.jl"),
        options=("--wrong-flag",),
        serializer="json",
        suffix=".json",
    )
    def task_run_jl_script(produces=Path("out.txt")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))
    tmp_path.joinpath("script.jl").touch()


def _mock_failing_julia_subprocess(monkeypatch):
    def fake_run(cmd, *, check=False):
        assert check is True
        raise subprocess.CalledProcessError(2, cmd)

    monkeypatch.setattr(
        "pytask_julia.execute.shutil.which",
        lambda x: "julia",  # noqa: ARG005
    )
    monkeypatch.setattr("pytask_julia.collect.subprocess.run", fake_run)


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
def test_run_jl_script_failure_w_tb_line(runner, tmp_path, monkeypatch):
    _write_failing_julia_task(tmp_path)
    _mock_failing_julia_subprocess(monkeypatch)

    result = runner.invoke(cli, [tmp_path.as_posix(), "--tb=line"])

    assert result.exit_code == ExitCode.FAILED
    normalized = "".join(result.output.split())
    assert "script.jl" in normalized
    assert "exit code 2" in result.output
    assert "Executing" not in result.output
    assert "Captured log" not in result.output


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

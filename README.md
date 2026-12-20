# pytask-julia

[![PyPI](https://img.shields.io/pypi/v/pytask-julia?color=blue)](https://pypi.org/project/pytask-julia)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/pytask-julia)](https://pypi.org/project/pytask-julia)
[![image](https://img.shields.io/conda/vn/conda-forge/pytask-julia.svg)](https://anaconda.org/conda-forge/pytask-julia)
[![image](https://img.shields.io/conda/pn/conda-forge/pytask-julia.svg)](https://anaconda.org/conda-forge/pytask-julia)
[![PyPI - License](https://img.shields.io/pypi/l/pytask-julia)](https://pypi.org/project/pytask-julia)
[![image](https://img.shields.io/github/actions/workflow/status/pytask-dev/pytask-julia/main.yml?branch=main)](https://github.com/pytask-dev/pytask-julia/actions?query=branch%3Amain)
[![image](https://codecov.io/gh/pytask-dev/pytask-julia/branch/main/graph/badge.svg)](https://codecov.io/gh/pytask-dev/pytask-julia)
[![pre-commit.ci status](https://results.pre-commit.ci/badge/github/pytask-dev/pytask-julia/main.svg)](https://results.pre-commit.ci/latest/github/pytask-dev/pytask-julia/main)
[![image](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/ambv/black)

______________________________________________________________________

Run Julia scripts with pytask.

## Installation

pytask-julia is available on [PyPI](https://pypi.org/project/pytask-julia) and
[Anaconda.org](https://anaconda.org/conda-forge/pytask-julia). Install it with

```console
$ uv add pytask-julia

# or

$ pixi add pytask-julia
```

You also need to have Julia installed and `julia` on your command line. Test it by
typing the following on the command line

```console
julia -h
```

If an error is shown instead of a help page, you can install Julia with

```console
pixi add julia
```

Conda-forge does not provide Julia on all platforms, so you can also choose one of the
installers on this [page](https://julialang.org/downloads/).

## Usage

To create a task that runs a Julia script, define a task function with the
`@pytask.mark.julia` decorator. The `script` keyword provides a path relative to the
task module to the Julia script.

```python
import pytask
from pathlib import Path
from pytask import task


@task(kwargs={"path": Path("out.csv")})
@pytask.mark.julia(script=Path("script.jl"))
def task_run_jl_script():
    pass
```

If you are wondering why the function body is empty, know that pytask-julia replaces the
body with a predefined internal function. See the section on implementation details for
more information.

### Dependencies and Products

Dependencies and products can be added as usual. Read this
[tutorial](https://pytask-dev.readthedocs.io/en/stable/tutorials/defining_dependencies_products.html).

For example, with the `@pytask.task` decorator as shown before. (The choice of the kwarg
name, here `path`, is arbitrary.)

### Accessing dependencies and products in the script

To access the paths of dependencies and products in the script, pytask-julia stores the
information by default in a `.json` file. The path to this file is passed as a
positional argument to the script. Inside the script, you can read the information.

```julia
import JSON

path_to_json = ARGS[1]  # Contains the path to the .json file.

config = JSON.parse(read(path_to_json, String))  # A dictionary.

config["path"]  # Is the path to the output file "../out.csv".
```

The `.json` file is stored in the same folder as the task in a `.pytask` directory.

To parse the JSON file, add [JSON.jl](https://github.com/JuliaIO/JSON.jl) to the
[Julia project used by the task](#managing-julia-environments).

You can also pass any other information to your script by using the `@task` decorator.

```python
@task(kwargs={"path": Path("out.csv"), "number": 1})
@pytask.mark.julia(script=Path("script.jl"))
def task_run_jl_script():
    pass
```

and inside the script use

```julia
config["number"]  # Is 1.
```

### Debugging

In case a task throws an error, you might want to execute the script independently from
pytask. After a failed execution, you see the command that executed the Julia script in
the report of the task. It looks roughly like this

```console
julia <options> -- script.jl <path-to>/.pytask/pytask-julia/<uuid>.json
```

### Managing Julia environments

A Julia project declares its direct dependencies in `Project.toml`. For example, if your
script imports `JSON`, add [JSON.jl](https://github.com/JuliaIO/JSON.jl) to that
project. From the directory where you want to keep `Project.toml`, run

```console
julia --project=. -e 'import Pkg; Pkg.add("JSON")'
```

#### Set up a cloned project

After cloning a repository, run the following command from the directory containing
`Project.toml` before running pytask.

```console
julia --project=. -e 'import Pkg; Pkg.instantiate()'
```

`--project=.` selects the project for this Julia process. Selecting a project alone does
not install its dependencies.
[`Pkg.instantiate()`](https://pkgdocs.julialang.org/v1/environments/) installs missing
packages using the versions recorded in `Manifest.toml`. If there is no manifest, it
resolves compatible versions and writes a new manifest. For reproducible research,
commit both files so collaborators can use the same versions.

#### Select a project for your tasks

Set `julia_project` in `pyproject.toml` to the **directory** containing `Project.toml`.
pytask-julia resolves relative paths from the pytask project root, normally the
directory containing `pyproject.toml`. If the two files are side by side, use

```toml
[tool.pytask.ini_options]
julia_project = "."
```

To override this default for one task, pass `project` to the Julia marker. Relative
paths for both `project` and `script` start in the directory containing the Python task
module.

```python
from pathlib import Path

import pytask
from pytask import task


@task(kwargs={"path": Path("out.csv")})
@pytask.mark.julia(script=Path("../scripts/model.jl"), project=".")
def task_run_model():
    pass
```

For example, if this task lives in `tasks/task_model.py`, the marker selects
`tasks/Project.toml` and runs `scripts/model.jl`. Omit `project="."` to use the project
at the repository root configured above.

pytask-julia passes the selected directory to Julia via `--project`. If you omit both
settings, Julia uses its usual startup environment.

#### Check for undeclared dependencies

Julia's
[default load path](https://docs.julialang.org/en/v1/manual/environment-variables/#JULIA_LOAD_PATH)
includes the active project, the shared environment for your Julia version and the
standard library. A script can therefore import a package from your shared environment
even if you forgot to add it to the project.

To check for this, select your project as shown above and run pytask with the shared
environment removed from the load path. In a POSIX shell, run

```console
JULIA_LOAD_PATH="@:@stdlib" pytask
```

On Windows, the path separator is `;`. In PowerShell, run

```powershell
$env:JULIA_LOAD_PATH = "@;@stdlib"
pytask
```

The PowerShell setting applies to the rest of the session.

### Command Line Options

Command line options can be passed via the `options` keyword argument.

```python
@task(kwargs={"path": Path("out.csv")})
@pytask.mark.julia(script=Path("script.jl"), options=["--threads", "2"])
def task_run_jl_script():
    pass
```

This example will execute the script using threads.

### Repeating tasks with different scripts or inputs

You can also repeat the execution of tasks, meaning executing multiple Julia scripts or
passing different command line arguments to the same Julia script.

The following task executes two Julia scripts, `script_0.jl` and `script_1.jl`, which
produce different outputs.

```python
for i in range(2):

    @task(kwargs={"path": Path(f"out_{i}.csv")})
    @pytask.mark.julia(script=Path(f"script_{i}.jl"))
    def task_execute_julia_script():
        pass
```

If you want to pass different inputs to the same Julia script, pass these arguments with
the `kwargs` keyword of the `@task` decorator.

```python
for i in range(2):

    @task(kwargs={"path": Path(f"out_{i}.csv"), "i": i})
    @pytask.mark.julia(script=Path("script.jl"))
    def task_execute_julia_script():
        pass
```

and inside the task access the argument `i` with

```julia
import JSON

path_to_json = ARGS[1]  # Contains the path to the .json file.

config = JSON.parse(read(path_to_json, String))  # A dictionary.

config["path"]  # Is the path to the output file "../output_{i}.csv".

config["i"]  # Is the number.
```

### Serializers

You can also serialize your data with any other tool you like. By default, pytask-julia
also supports YAML (if PyYaml is installed).

Use the `serializer` keyword arguments of the `@pytask.mark.julia` decorator with

```python
@pytask.mark.julia(script=Path("script.jl"), serializer="yaml")
def task_example(): ...
```

And in your Julia script use

```julia
import YAML
config = YAML.load_file(ARGS[1])
```

Add `YAML` to the Julia project used by this task.

If you need a custom serializer, you can also provide any callable for `serializer`
which transforms data into a string. Use `suffix` to set the correct file ending.

Here is a replication of the JSON example.

```python
import json


@pytask.mark.julia(script=Path("script.jl"), serializer=json.dumps, suffix=".json")
def task_example(): ...
```

### Configuration

You can influence the default behavior of pytask-julia with some configuration values.
Place them into a `pyproject.toml` file.

**`julia_serializer`**

Use this option to change the default serializer.

```toml
[tool.pytask.ini_options]
julia_serializer = "json"
```

**`julia_suffix`**

Use this option to set the default suffix of the file which contains serialized paths to
dependencies, products and more.

```toml
[tool.pytask.ini_options]
julia_suffix = ".json"
```

**`julia_options`**

Use this option to set default options for each task which are separated by whitespace.

```toml
[tool.pytask.ini_options]
julia_options = ["--threads", 2]
```

**`julia_project`**

Set the [default Julia project](#managing-julia-environments) for all tasks. For
example, if `Project.toml` is in an `environment` directory next to `pyproject.toml`,
use

```toml
[tool.pytask.ini_options]
julia_project = "environment"
```

## Changes

Consult the [release notes](CHANGES.md) to find out about what is new.

## Development

From the root of the pytask-julia repository, install the Julia dependencies for the
test suite with

```console
julia --project=. -e 'import Pkg; Pkg.instantiate()'
```

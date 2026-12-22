"""Phase 4 — Running LLM-generated Pandas code.

Two independent layers:

1. A static check (`validate_code_safety`) parses the code with `ast` and
   refuses imports, loops, private attributes, and file or string-evaluation
   methods.
2. The code runs in a separate, short-lived Python process
   (`sandbox_worker.py`) that has none of this server's environment variables,
   a time limit, and a memory limit on Linux.

Layer 1 alone is not enough: a block-list always misses something, for example
`pd.io.common.os.environ`, which contains no forbidden word. This is still not
full isolation: the child runs as the same user and could reach the network or
disk if layer 1 were bypassed. A multi-tenant product should use a container.
"""
import ast
import json
import os
import pickle
import subprocess
import sys
import tempfile
from pathlib import Path

import matplotlib
import pandas as pd

WORKER_PATH = Path(__file__).with_name("sandbox_worker.py")
TIME_LIMIT_SECONDS = 30

FORBIDDEN_NAMES = {
    "os", "sys", "subprocess", "shutil", "socket", "requests", "pathlib", "importlib",
    "open", "eval", "exec", "compile", "input",
    "globals", "locals", "vars", "getattr", "setattr", "delattr",
    "exit", "quit", "help", "breakpoint", "memoryview",
}

FORBIDDEN_NODE_TYPES = (
    ast.Import, ast.ImportFrom,
    ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
    ast.With, ast.AsyncWith, ast.Try,
    ast.For, ast.AsyncFor, ast.While,
    ast.Global, ast.Nonlocal,
)

# These evaluate strings as code or attribute paths, which ast cannot see into.
STRING_EVALUATORS = {"eval", "query", "format", "format_map"}

FILE_ACCESS = {
    "load", "loads", "save", "savez", "savez_compressed", "savetxt", "loadtxt",
    "genfromtxt", "fromfile", "tofile", "fromregex", "memmap", "DataSource",
    "dump", "dumps", "savefig", "imread", "imsave", "load_dataset",
    "ExcelFile", "ExcelWriter", "HDFStore",
}

SAFE_TO_METHODS = {
    "to_dict", "to_frame", "to_list", "to_numpy", "to_datetime", "to_numeric",
    "to_period", "to_timestamp", "to_timedelta", "to_series", "to_flat_index",
}


class CodeSafetyError(Exception):
    """Raised when LLM-generated code fails the static safety check."""


class CodeExecutionError(Exception):
    """Raised when code that passed the safety check still fails at runtime."""


def _is_file_access(name: str) -> bool:
    return (
        name in FILE_ACCESS
        or name.startswith("read_")
        or (name.startswith("to_") and name not in SAFE_TO_METHODS)
    )


def validate_code_safety(code: str) -> None:
    """Raise CodeSafetyError if the code breaks any static rule."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as exc:
        raise CodeSafetyError(f"Generated code has a syntax error: {exc}") from exc

    for node in ast.walk(tree):
        if isinstance(node, FORBIDDEN_NODE_TYPES):
            raise CodeSafetyError(f"Generated code uses a disallowed construct: {type(node).__name__}.")
        if isinstance(node, ast.Name) and (node.id in FORBIDDEN_NAMES or node.id.startswith("__")):
            raise CodeSafetyError(f"Generated code references a disallowed name: '{node.id}'.")
        if isinstance(node, ast.Attribute) and (
            node.attr.startswith("_") or node.attr in STRING_EVALUATORS or _is_file_access(node.attr)
        ):
            raise CodeSafetyError(f"Generated code accesses a disallowed attribute: '{node.attr}'.")
        # df.apply("to_csv") calls a method by its name, so names in strings count.
        # Column labels such as df["to_city"] are subscripts and stay allowed.
        if isinstance(node, ast.Call):
            for argument in [*node.args, *(keyword.value for keyword in node.keywords)]:
                for child in ast.walk(argument):
                    if isinstance(child, ast.Constant) and isinstance(child.value, str) and (
                        "__" in child.value or child.value in STRING_EVALUATORS
                        or child.value in FILE_ACCESS or child.value.startswith("read_")
                        or child.value in {"to_csv", "to_pickle", "to_json", "to_excel", "to_parquet",
                                           "to_hdf", "to_sql", "to_html", "to_feather", "to_stata",
                                           "to_xml", "to_latex", "to_markdown", "to_string",
                                           "to_clipboard", "to_orc", "to_gbq"}
                    ):
                        raise CodeSafetyError(f"Generated code passes a disallowed string: '{child.value}'.")


def _worker_environment() -> dict[str, str]:
    """A fresh environment: no database URI and no API keys."""
    environment = {
        "MPLCONFIGDIR": matplotlib.get_cachedir(),  # reuse the font cache
        "MPLBACKEND": "Agg",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    # Windows cannot start Python without these; none of them hold secrets.
    for name in ("SYSTEMROOT", "TEMP", "TMP"):
        if name in os.environ:
            environment[name] = os.environ[name]
    return environment


def execute_pandas_code(code: str, df: pd.DataFrame) -> dict:
    """Validate the code, then run it on a copy of the data in a child process.

    Returns {"result": <JSON-safe value>, "chart_base64": <str | None>}.
    This blocks, so async callers should use `asyncio.to_thread`.
    """
    validate_code_safety(code)
    try:
        completed = subprocess.run(
            [sys.executable, str(WORKER_PATH)],
            input=pickle.dumps({"code": code, "df": df}),
            capture_output=True,
            env=_worker_environment(),
            cwd=tempfile.gettempdir(),
            timeout=TIME_LIMIT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise CodeExecutionError(f"The code took longer than {TIME_LIMIT_SECONDS} seconds.") from exc

    try:
        # JSON, never pickle: unpickling the child's output could run code here.
        reply = json.loads(completed.stdout)
    except ValueError as exc:
        raise CodeExecutionError("The code was stopped, probably because it used too much memory.") from exc
    if "error" in reply:
        raise CodeExecutionError(reply["error"])
    return reply

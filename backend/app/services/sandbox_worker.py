"""Child process that runs one piece of generated code, then exits.

Started by code_executor.py. Reads a pickled {code, df} from stdin and writes
one JSON object to stdout. Never import this module from the server.
"""
import builtins
import json
import math
import pickle
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace

MAX_ROWS = 50
MEMORY_LIMIT_BYTES = 2 * 1024**3
CPU_LIMIT_SECONDS = 25

SAFE_BUILTINS = {
    name: getattr(builtins, name)
    for name in (
        "len", "range", "sum", "min", "max", "round", "abs", "sorted",
        "list", "dict", "set", "tuple", "str", "int", "float", "bool",
        "enumerate", "zip", "map", "filter", "any", "all", "reversed",
        "isinstance", "print", "slice",
    )
}


def limit_resources() -> None:
    try:
        import resource  # Linux and macOS only
    except ImportError:
        return
    for limit, value in (
        (resource.RLIMIT_AS, MEMORY_LIMIT_BYTES),
        (resource.RLIMIT_CPU, CPU_LIMIT_SECONDS),
    ):
        try:
            resource.setrlimit(limit, (value, value))
        except (ValueError, OSError):
            pass  # macOS refuses some limits; the parent's timeout still applies


def without_submodules(module: ModuleType, **extra: object) -> SimpleNamespace:
    """Expose a library's functions but not its submodules, so code cannot walk
    from `pd` to `pd.io.common.os`."""
    public = {}
    for name in dir(module):
        if name.startswith("_"):
            continue
        try:
            value = getattr(module, name)
        except Exception:
            continue
        if not isinstance(value, ModuleType):
            public[name] = value
    return SimpleNamespace(**{**public, **extra})


def to_json_safe(value: object, pd, np) -> object:
    """Convert to types that JSON and MongoDB both accept (string keys, no NaN)."""
    if isinstance(value, pd.DataFrame):
        if not isinstance(value.index, pd.RangeIndex):
            # Keep group labels. Drop leftover row numbers and duplicated names.
            row_numbers = value.index.name is None and pd.api.types.is_integer_dtype(value.index)
            clash = row_numbers or any(name in value.columns for name in value.index.names)
            value = value.reset_index(drop=clash)
        value = value.head(MAX_ROWS)
        columns = [" / ".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in value.columns]
        return [
            {column: to_json_safe(cell, pd, np) for column, cell in zip(columns, row)}
            for row in value.itertuples(index=False, name=None)
        ]
    if isinstance(value, pd.Series):
        return to_json_safe(dict(zip(value.index[:MAX_ROWS], value.iloc[:MAX_ROWS])), pd, np)
    if isinstance(value, dict):
        return {
            " / ".join(map(str, key)) if isinstance(key, tuple) else str(key): to_json_safe(item, pd, np)
            for key, item in list(value.items())[:MAX_ROWS]
        }
    if isinstance(value, (list, tuple, set, np.ndarray, pd.Index, pd.api.extensions.ExtensionArray)):
        items = [to_json_safe(item, pd, np) for item in list(value)[:MAX_ROWS]]
        # The UI draws a list as a table, so plain values become one column.
        return [item if isinstance(item, dict) else {"value": item} for item in items]
    if value is None or value is pd.NaT or value is pd.NA:
        return None
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime, date, timedelta, pd.Period, pd.Interval)):
        return str(value)
    return str(value)[:500]


def run(code: str, df) -> dict:
    import numpy as np
    import pandas as pd

    namespace = {
        "__builtins__": SAFE_BUILTINS,
        "df": df,
        "pd": without_submodules(pd),
        "np": without_submodules(np, linalg=without_submodules(np.linalg),
                                 random=without_submodules(np.random)),
        "result": None,
    }
    draws = "plt" in code or "sns" in code or ".plot" in code or ".hist" in code or ".boxplot" in code
    if draws:  # these imports are slow and use memory, so only when needed
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from app.utils.plotting import ACCENT_DATA, ACCENT_INSIGHT, TEXT_COLOR, fig_to_base64, style_axes
        import matplotlib.pyplot as plt
        import seaborn as sns

        sns.set_palette([ACCENT_DATA, ACCENT_INSIGHT, "#7C9CE0", "#E0685A", "#B48BD9", "#8FBF6A"])
        namespace.update(plt=without_submodules(plt), sns=without_submodules(sns))

    # One namespace, not separate globals and locals, so lambdas can see `df`.
    exec(compile(code, "<generated_code>", "exec"), namespace)

    chart = None
    if draws and plt.get_fignums():
        for axes in plt.gcf().axes:
            style_axes(axes)  # dark theme, otherwise labels are black on dark
            if legend := axes.get_legend():
                legend.get_frame().set_alpha(0)
                for text in [legend.get_title(), *legend.get_texts()]:
                    text.set_color(TEXT_COLOR)
        chart = fig_to_base64(plt.gcf())
    result = namespace.get("result")
    if chart and type(result).__module__.startswith(("matplotlib", "seaborn")):
        result = None  # `result = sns.barplot(...)`: the chart is the answer
    return {"result": to_json_safe(result, pd, np), "chart_base64": chart}


def main() -> None:
    output, sys.stdout = sys.stdout, sys.stderr  # generated print() must not mix with JSON
    payload = pickle.loads(sys.stdin.buffer.read())
    limit_resources()
    try:
        reply = run(payload["code"], payload["df"])
    except MemoryError:
        reply = {"error": "The code used too much memory."}
    except Exception as exc:
        reply = {"error": f"{type(exc).__name__}: {exc}"[:500]}
    output.write(json.dumps(reply))
    output.flush()


if __name__ == "__main__":
    main()

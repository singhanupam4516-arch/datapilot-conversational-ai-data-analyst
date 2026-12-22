"""Phase 4 tests — the executor is the most security-critical module, so it
gets the most thorough coverage."""
import pytest

from app.services import code_executor


@pytest.mark.parametrize("label,snippet", [
    ("import", "import os\nresult = os.listdir('.')"),
    ("import-from", "from os import system\nresult = 1"),
    ("dunder-escape", "result = ().__class__.__base__.__subclasses__()"),
    ("eval", "result = eval('1+1')"),
    ("exec", "exec('x=1')\nresult = x"),
    ("open", "f = open('/etc/passwd')\nresult = f.read()"),
    ("dunder-import", "result = __import__('os').getcwd()"),
    ("for-loop", "total = 0\nfor i in range(10):\n    total += i\nresult = total"),
    ("while-loop", "i = 0\nwhile i < 3:\n    i += 1\nresult = i"),
    ("function-def", "def f():\n    return 1\nresult = f()"),
    ("try-except", "try:\n    result = 1/0\nexcept Exception:\n    result = -1"),
    ("subprocess", "import subprocess\nresult = subprocess.run(['ls']).returncode"),
    ("globals", "result = globals()"),
])
def test_dangerous_code_is_blocked(label, snippet, cleaned_sample_df):
    with pytest.raises(code_executor.CodeSafetyError):
        code_executor.execute_pandas_code(snippet, cleaned_sample_df)


def test_syntax_error_is_reported_as_safety_error(cleaned_sample_df):
    with pytest.raises(code_executor.CodeSafetyError):
        code_executor.execute_pandas_code("result = = 5", cleaned_sample_df)


def test_safe_scalar_result(cleaned_sample_df):
    out = code_executor.execute_pandas_code(
        "result = df.groupby('region')['revenue'].sum().idxmax()", cleaned_sample_df
    )
    assert out["result"] == "North"
    assert out["chart_base64"] is None


def test_safe_dataframe_result_serializes_to_records(cleaned_sample_df):
    out = code_executor.execute_pandas_code(
        "result = df.groupby('product')['revenue'].sum().reset_index()", cleaned_sample_df
    )
    assert isinstance(out["result"], list)
    assert isinstance(out["result"][0], dict)


def test_chart_generating_code_returns_base64_png(cleaned_sample_df):
    out = code_executor.execute_pandas_code(
        "sns.barplot(data=df, x='region', y='revenue')\nresult = 'ok'", cleaned_sample_df
    )
    assert out["chart_base64"] is not None
    assert len(out["chart_base64"]) > 100


def test_generated_code_cannot_mutate_the_original_dataframe(cleaned_sample_df):
    original_columns = list(cleaned_sample_df.columns)
    code_executor.execute_pandas_code(
        "df.drop(columns=['region'], inplace=True)\nresult = df.shape", cleaned_sample_df
    )
    assert list(cleaned_sample_df.columns) == original_columns


def test_numpy_scalars_are_serialized_to_native_python_types(cleaned_sample_df):
    out = code_executor.execute_pandas_code("result = df['revenue'].mean()", cleaned_sample_df)
    assert isinstance(out["result"], float)


@pytest.mark.parametrize("snippet", [
    "result = pd.io.common.os.getcwd()",
    "result = len(pd.io.common.os.environ)",
    "result = pd.read_csv('/etc/passwd')",
    "result = df.to_csv('/tmp/leak.csv')",
    "result = df.apply('to_csv', path_or_buf='/tmp/leak.csv')",
    "result = df.query('@pd.io.common.os.getcwd()')",
    "result = '{0.__init__.__globals__}'.format(df)",
    "result = np.load('/tmp/x.npy', allow_pickle=True)",
])
def test_bypasses_of_the_first_sandbox_are_blocked(snippet, cleaned_sample_df):
    with pytest.raises((code_executor.CodeSafetyError, code_executor.CodeExecutionError)):
        code_executor.execute_pandas_code(snippet, cleaned_sample_df)


def test_child_process_has_no_secrets(monkeypatch):
    monkeypatch.setenv("MONGODB_URI", "mongodb://secret")
    monkeypatch.setenv("LLM_API_KEY", "secret")
    assert "secret" not in str(code_executor._worker_environment())


def test_slow_code_is_stopped(monkeypatch, cleaned_sample_df):
    monkeypatch.setattr(code_executor, "TIME_LIMIT_SECONDS", 3)
    with pytest.raises(code_executor.CodeExecutionError):
        code_executor.execute_pandas_code("result = sum(x for x in range(10**12))", cleaned_sample_df)


def test_lambda_can_use_df(cleaned_sample_df):
    out = code_executor.execute_pandas_code(
        "result = df.groupby('region')['revenue'].apply(lambda s: s.sum() / df['revenue'].sum())",
        cleaned_sample_df,
    )
    assert sum(out["result"].values()) == pytest.approx(1)


@pytest.mark.parametrize("snippet,first_key", [
    ("result = df.groupby('region')[['revenue']].sum()", "region"),
    ("result = df['region'].unique()", "value"),
])
def test_labels_survive_serialization(snippet, first_key, cleaned_sample_df):
    assert first_key in code_executor.execute_pandas_code(snippet, cleaned_sample_df)["result"][0]


def test_keys_are_strings_and_nan_becomes_null(cleaned_sample_df):
    out = code_executor.execute_pandas_code(
        "result = pd.Series({1: float('nan'), 2: 3.0})", cleaned_sample_df)
    assert out["result"] == {"1": None, "2": 3.0}


def test_column_named_like_a_method_still_works(cleaned_sample_df):
    df = cleaned_sample_df.rename(columns={"region": "to_city"})
    assert code_executor.execute_pandas_code("result = df['to_city'].nunique()", df)["result"] == 4

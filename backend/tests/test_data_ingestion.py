"""Phase 1 tests — dtype standardization and null imputation."""
import pandas as pd
import pytest

from app.services import data_ingestion


def test_load_dataframe_rejects_unsupported_extension():
    with pytest.raises(data_ingestion.UnsupportedFileTypeError):
        data_ingestion.load_dataframe("notes.txt", b"hello")


def test_load_dataframe_rejects_empty_file():
    with pytest.raises(ValueError):
        data_ingestion.load_dataframe("empty.csv", b"col_a,col_b\n")


def test_cleaning_removes_all_nulls(cleaned_sample_df):
    assert cleaned_sample_df.isna().sum().sum() == 0


def test_cleaning_coerces_numeric_text_column(cleaned_sample_df):
    # "revenue" arrives as text ("1,200.50") and must become numeric.
    assert pd.api.types.is_numeric_dtype(cleaned_sample_df["revenue"])


def test_cleaning_parses_date_column(cleaned_sample_df):
    assert pd.api.types.is_datetime64_any_dtype(cleaned_sample_df["order_date"])


def test_cleaning_preserves_leading_zeros_in_identifier_columns():
    df = pd.DataFrame({"zip_code": ["02134", "90210", "60601", None]})
    cleaned = data_ingestion.clean_dataframe(df)
    assert not pd.api.types.is_numeric_dtype(cleaned["zip_code"])
    assert cleaned["zip_code"].iloc[0] == "02134"


def test_build_upload_summary_shape(cleaned_sample_df):
    summary = data_ingestion.build_upload_summary(cleaned_sample_df, "sample.csv", "session-123")
    assert summary["session_id"] == "session-123"
    assert summary["row_count"] == cleaned_sample_df.shape[0]
    assert summary["column_count"] == cleaned_sample_df.shape[1]
    assert len(summary["columns"]) == cleaned_sample_df.shape[1]

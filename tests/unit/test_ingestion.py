import pandas as pd
import pytest

from data_pipeline.ingestion import IngestionError, load_raw

HEADER = "Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"


def write(tmp_path, body, header=HEADER):
    p = tmp_path / "t.csv"
    p.write_text(header + body)
    return p


def test_load_ok(tmp_path):
    p = write(tmp_path, "489434,85048,BALL,12,2009-12-01 07:45:00,6.95,13085.0,United Kingdom\n"
                        "C489435,79323P,LIGHTS,-1,2009-12-01 09:00:00,6.75,,France\n")
    df = load_raw(p)
    assert list(df.columns)[:3] == ["facture", "reference", "designation"]
    assert df["quantite"].dtype == "int64"
    assert pd.api.types.is_datetime64_any_dtype(df["date"])
    assert df["reference"].tolist() == ["85048", "79323P"]
    assert df["id_client"].isna().tolist() == [False, True]


def test_missing_column(tmp_path):
    p = write(tmp_path, "1,2,3\n", header="Invoice,StockCode,Description\n")
    with pytest.raises(IngestionError):
        load_raw(p)


def test_bad_date(tmp_path):
    p = write(tmp_path, "1,A,X,1,pas-une-date,1.0,1.0,UK\n")
    with pytest.raises(IngestionError):
        load_raw(p)


def test_file_not_found(tmp_path):
    with pytest.raises(IngestionError):
        load_raw(tmp_path / "absent.csv")

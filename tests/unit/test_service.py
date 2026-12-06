import pandas as pd

from forecasting.baseline import NaiveModel
from forecasting.predict import ForecastService
from forecasting.train import save_model

PREVISION_COLUMNS = [
    "id_produit",
    "date_prevue",
    "quantite_prevue",
    "borne_inf",
    "borne_sup",
    "modele",
    "date_calcul",
]


def test_forecast_service_roundtrip(tmp_path):
    series = pd.Series(
        [10.0, 12.0, 11.0, 14.0],
        index=pd.date_range("2024-01-01", periods=4, freq="D"),
    )
    model = NaiveModel().fit(series)
    save_model(model, {"alpha": 0.05}, tmp_path / "P001")

    service = ForecastService(tmp_path)
    assert service.list_products() == ["P001"]

    forecast = service.generate("P001", horizon=3)
    assert list(forecast.columns) == PREVISION_COLUMNS
    assert len(forecast) == 3
    assert (forecast["quantite_prevue"] >= 0).all()
    assert forecast["date_prevue"].iloc[0] == pd.Timestamp("2024-01-05")
    assert service.cumulative_demand("P001", lead_time=3) == 42.0

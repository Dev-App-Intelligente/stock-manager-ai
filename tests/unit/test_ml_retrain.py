"""Tests du service de réentraînement M3 sans Docker réel."""

from __future__ import annotations

import json
import struct
from dataclasses import replace
from pathlib import Path

import pytest
from app.services import ml_retrain_service as service


class FakeDb:
    def __init__(self):
        self.added = []
        self.commits = 0
        self.rolled_back = 0

    def get(self, *_args):
        return None

    def add(self, item):
        self.added.append(item)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rolled_back += 1

    def execute(self, *_args, **_kwargs):
        return []

    def scalars(self, *_args, **_kwargs):
        class _Result:
            def all(self):
                return []

        return _Result()


class FakeDocker:
    def __init__(self, *, state=None, logs=b""):
        self.containers = []
        self.created = None
        self.started = []
        self.removed = []
        self.state = state or {"Running": False, "Status": "exited", "ExitCode": 0}
        self.logs_raw = logs

    def list_containers(self, *, all=True):
        return self.containers

    def inspect(self, _container_id):
        return {"Id": _container_id, "State": self.state, "Config": {"Env": []}}

    def create_container(self, name, payload):
        self.created = (name, payload)
        return {"Id": "cid-123"}

    def start(self, container_id):
        self.started.append(container_id)

    def remove(self, container_id, *, force=True):
        self.removed.append(container_id)

    def logs(self, _container_id, *, tail=80):
        return self.logs_raw.decode("utf-8", errors="replace")

    def read_archive_file(self, _container_id, _path):
        raise AssertionError("non appelé dans ces tests")


def _config(tmp_path: Path, **overrides):
    sock = tmp_path / "docker.sock"
    sock.write_text("", encoding="utf-8")
    base = service.RetrainConfig(
        enabled=True,
        socket_path=str(sock),
        image="stock_trainer:local",
        network="net-test",
        dataset_host="/data/dataset",
        output_host="/data/output",
        tracking_uri="http://stock_mlflow:5000",
        experiment="m3-demand-forecasting",
        alias="champion",
        max_products=5,
        timeout_seconds=900,
    )
    return replace(base, **overrides) if overrides else base


def _docker_frame(text: str, stream: int = 1) -> bytes:
    data = text.encode("utf-8")
    return bytes([stream, 0, 0, 0]) + struct.pack(">I", len(data)) + data


def test_decode_docker_logs_multiplexed_stream():
    raw = _docker_frame("ligne 1\n") + _docker_frame("ligne 2\n", stream=2)
    assert service.decode_docker_logs(raw) == "ligne 1\nligne 2\n"
    assert service.decode_docker_logs(b"texte brut") == "texte brut"


def test_merge_csv_text_replaces_keys_and_preserves_crlf():
    existing = (
        "id_produit,date_prevue,quantite_prevue,borne_inf,borne_sup,modele,date_calcul\r\n"
        "A,2026-01-01,1,0,2,naive,2026-01-01 00:00:00\r\n"
        "B,2026-01-01,5,0,9,naive,2026-01-01 00:00:00\r\n"
        "B,2026-01-02,6,0,9,naive,2026-01-01 00:00:00\r\n"
    )
    incoming = (
        "id_produit,date_prevue,quantite_prevue,borne_inf,borne_sup,modele,date_calcul\n"
        "B,2026-01-01,7,0,12,sma_7,2026-05-05 10:00:00\n"
        "B,2026-01-02,8,0,12,sma_7,2026-05-05 10:00:00\n"
    )
    merged, report = service.merge_csv_text(
        existing,
        incoming,
        key_fields=["id_produit", "date_prevue"],
        required_columns=service.PREVISIONS_COLUMNS,
    )
    assert "\r\n" in merged
    rows = service._csv_rows(merged)
    assert len(rows) == 3
    assert rows[0]["id_produit"] == "A" and rows[0]["quantite_prevue"] == "1"
    assert rows[1]["modele"] == "sma_7" and rows[1]["quantite_prevue"] == "7"
    assert report["incoming_rows"] == 2
    assert report["total_rows"] == 3


def test_merge_csv_text_rejects_missing_columns():
    with pytest.raises(service.RetrainError, match="Colonnes manquantes"):
        service.merge_csv_text(
            "a,b\n1,2\n",
            "a,b\n1,3\n",
            key_fields=["a"],
            required_columns=["a", "c"],
        )


def test_start_retrain_creates_container_with_expected_mounts_and_labels(tmp_path):
    cfg = _config(tmp_path)
    docker = FakeDocker()
    db = FakeDb()
    result = service.start_retrain(db=db, user_id=None, config=cfg, client=docker)

    assert result["status"] == "running"
    assert result["run_name"].startswith("app-retrain-")
    name, payload = docker.created
    assert name.startswith("stock_retrain_")
    assert payload["Image"] == "stock_trainer:local"
    assert payload["HostConfig"]["NetworkMode"] == "net-test"
    assert payload["HostConfig"]["Binds"] == [
        "/data/dataset:/data/dataset:ro",
        "/data/output:/output",
    ]
    assert payload["Labels"]["stock.retrain"] == "true"
    assert "MLFLOW_ENABLED=true" in payload["Env"]
    assert "MLFLOW_MODEL_ALIAS=champion" in payload["Env"]
    assert docker.started == ["cid-123"]
    assert db.commits == 1
    assert db.added[0].action == service.START_ACTION


def test_start_retrain_rejects_when_job_already_running(tmp_path):
    cfg = _config(tmp_path)
    docker = FakeDocker(state={"Running": True, "Status": "running", "ExitCode": 0})
    docker.containers = [{"Id": "existing", "Created": 1}]
    with pytest.raises(service.RetrainBusyError):
        service.start_retrain(db=FakeDb(), user_id=None, config=cfg, client=docker)


def test_start_retrain_requires_enabled_and_socket(tmp_path):
    disabled = _config(tmp_path, enabled=False)
    with pytest.raises(service.RetrainUnavailableError, match="désactivé"):
        service.start_retrain(
            db=FakeDb(), user_id=None, config=disabled, client=FakeDocker()
        )
    missing = _config(tmp_path, socket_path=str(tmp_path / "absent.sock"))
    with pytest.raises(service.RetrainUnavailableError, match="Socket Docker"):
        service.start_retrain(
            db=FakeDb(), user_id=None, config=missing, client=FakeDocker()
        )


def test_get_status_returns_disabled_state_without_docker(tmp_path):
    cfg = _config(tmp_path, enabled=False, socket_path=str(tmp_path / "absent.sock"))
    status = service.get_status(db=None, config=cfg, client=None)
    assert status["status"] == "never"
    assert status["enabled"] is False
    assert "ML_RETRAIN_ENABLED" in status["reason"]


def test_get_status_reports_succeeded_job(tmp_path):
    cfg = _config(tmp_path)
    docker = FakeDocker(logs=_docker_frame("entraînement terminé\n"))
    docker.containers = [
        {
            "Id": "cid-123",
            "Created": 10,
            "Labels": {
                "stock.retrain.job_id": "job-1",
                "stock.retrain.run_name": "app-retrain-test",
            },
            "Names": ["/stock_retrain_test"],
        }
    ]
    docker.state = {
        "Running": False,
        "Status": "exited",
        "ExitCode": 0,
        "StartedAt": "2026-12-27T20:00:00.000000000Z",
        "FinishedAt": "2026-12-27T20:02:00.000000000Z",
    }
    status = service.get_status(db=None, config=cfg, client=docker)
    assert status["status"] == "succeeded"
    assert status["job_id"] == "job-1"
    assert status["run_name"] == "app-retrain-test"
    assert status["elapsed_seconds"] == 120.0
    assert "entraînement terminé" in status["logs_tail"]
    assert status["applied"] is False


def test_get_status_reports_failed_job(tmp_path):
    cfg = _config(tmp_path)
    docker = FakeDocker(logs=b"boom\n")
    docker.containers = [{"Id": "cid-9", "Created": 1, "Labels": {}, "Names": []}]
    docker.state = {"Running": False, "Status": "exited", "ExitCode": 1}
    status = service.get_status(db=None, config=cfg, client=docker)
    assert status["status"] == "failed"
    assert status["exit_code"] == 1


def test_docker_unavailable_maps_to_error():
    client = service.DockerUnixClient("/tmp/definitely-absent-stock-docker.sock", timeout=0.1)
    with pytest.raises(service.RetrainUnavailableError):
        client.list_containers()


def test_config_from_env_defaults(monkeypatch):
    for key in list(service.os.environ):
        if key.startswith("ML_RETRAIN_"):
            monkeypatch.delenv(key, raising=False)
    cfg = service.RetrainConfig.from_env()
    assert cfg.enabled is False
    assert cfg.image == "stock_trainer:local"
    assert cfg.max_products == 5
    assert cfg.alias == "champion"


def test_container_payload_is_valid_json():
    cfg = service.RetrainConfig(
        enabled=True,
        socket_path="/var/run/docker.sock",
        image="stock_trainer:local",
        network="net",
        dataset_host="/d",
        output_host="/o",
        tracking_uri="http://mlflow:5000",
        experiment="exp",
        alias="champion",
        max_products=5,
        timeout_seconds=900,
    )
    payload = service._container_payload(
        cfg, run_name="run", job_id="job", user_id=7
    )
    assert json.loads(json.dumps(payload))["Labels"]["stock.retrain.user_id"] == "7"

"""Déclenchement et suivi du réentraînement M3 depuis l'API M1.

L'API M1 ne contient pas les dépendances ML (statsmodels, MLflow...). Le
réentraînement est donc exécuté dans un conteneur ponctuel construit à partir
de l'image ``stock_trainer`` via l'API Docker locale (socket Unix monté dans
le conteneur API). Une fois le conteneur terminé, ses artefacts sont lus via
l'API Docker, fusionnés dans les résultats M1 et appliqués à PostgreSQL pour
M4. Tout est journalisé dans ``journal_actions``.
"""

from __future__ import annotations

import csv
import http.client
import io
import json
import os
import re
import socket
import struct
import tarfile
import tempfile
import threading
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.security import create_token
from app.models.inventory import JournalAction, Utilisateur
from app.services.forecast_service import results_dir

RETRAIN_LABEL = "stock.retrain"
START_ACTION = "LANCEMENT_REENTRAINEMENT_M3"
APPLIED_ACTION = "REENTRAINEMENT_M3_APPLIQUE"
MLFLOW_PUBLIC_URL = "https://mlflow.naoufalelouahabi.com"
PREVISIONS_COLUMNS = [
    "id_produit",
    "date_prevue",
    "quantite_prevue",
    "borne_inf",
    "borne_sup",
    "modele",
    "date_calcul",
]
METRICS_COLUMNS = [
    "product_id",
    "model",
    "status",
    "selection_strategy",
    "n_train",
    "n_test",
    "test_mae",
    "test_rmse",
    "test_mape",
    "test_wape",
    "zero_ratio",
    "primary_metric_used",
    "mlflow_run_id",
    "mlflow_model_version",
]

_APPLY_LOCK = threading.Lock()


class RetrainError(RuntimeError):
    """Erreur générique du réentraînement."""


class RetrainBusyError(RetrainError):
    """Un réentraînement est déjà en cours."""


class RetrainUnavailableError(RetrainError):
    """Le réentraînement n'est pas configuré sur ce déploiement."""


@dataclass(frozen=True)
class RetrainConfig:
    enabled: bool
    socket_path: str
    image: str
    network: str
    dataset_host: str
    output_host: str
    tracking_uri: str
    experiment: str
    alias: str
    max_products: int
    timeout_seconds: int

    @classmethod
    def from_env(cls) -> RetrainConfig:
        enabled = os.getenv("ML_RETRAIN_ENABLED", "false").strip().lower() in {
            "1",
            "true",
            "oui",
            "yes",
            "on",
        }
        try:
            max_products = int(os.getenv("ML_RETRAIN_MAX_PRODUCTS", "5"))
        except ValueError:
            max_products = 5
        try:
            timeout_seconds = int(os.getenv("ML_RETRAIN_TIMEOUT_SECONDS", "900"))
        except ValueError:
            timeout_seconds = 900
        return cls(
            enabled=enabled,
            socket_path=os.getenv("ML_RETRAIN_DOCKER_SOCKET", "/var/run/docker.sock"),
            image=os.getenv("ML_RETRAIN_IMAGE", "stock_trainer:local"),
            network=os.getenv("ML_RETRAIN_NETWORK", "stock-manager-ai_default"),
            dataset_host=os.getenv("ML_RETRAIN_DATASET_HOST", "./dataset"),
            output_host=os.getenv("ML_RETRAIN_OUTPUT_HOST", "./ml_output"),
            tracking_uri=os.getenv(
                "ML_RETRAIN_TRACKING_URI", "http://stock_mlflow:5000"
            ),
            experiment=os.getenv("ML_RETRAIN_EXPERIMENT", "m3-demand-forecasting"),
            alias=os.getenv("ML_RETRAIN_MODEL_ALIAS", "champion"),
            max_products=max(1, max_products),
            timeout_seconds=max(30, timeout_seconds),
        )

    @property
    def available(self) -> bool:
        return self.enabled and Path(self.socket_path).exists()


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str, timeout: float = 20.0) -> None:
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self.socket_path)
        self.sock = sock


class DockerUnixClient:
    """Client minimal de l'API Docker sur socket Unix (sans dépendance externe)."""

    def __init__(self, socket_path: str, timeout: float = 20.0) -> None:
        self.socket_path = socket_path
        self.timeout = timeout

    def request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        raw: bool = False,
        timeout: float | None = None,
    ) -> Any:
        headers: dict[str, str] = {"Host": "localhost"}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        connection = _UnixHTTPConnection(
            self.socket_path, timeout=timeout or self.timeout
        )
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            content = response.read()
            status = response.status
            response_headers = dict(response.getheaders())
        except OSError as exc:
            raise RetrainUnavailableError(
                f"Socket Docker indisponible ({self.socket_path}) : {exc}"
            ) from exc
        finally:
            connection.close()
        if status >= 400:
            message = content.decode("utf-8", errors="replace")[:400]
            try:
                detail = json.loads(message).get("message", message)
            except ValueError:
                detail = message
            raise RetrainError(f"API Docker ({status}) : {detail}")
        if raw:
            return content, response_headers
        if not content:
            return {}
        try:
            return json.loads(content.decode("utf-8"))
        except ValueError:
            return {"raw": content.decode("utf-8", errors="replace")}

    # -- opérations Docker utiles -----------------------------------------
    def list_containers(self, *, all: bool = True) -> list[dict[str, Any]]:
        filters = json.dumps({"label": [f"{RETRAIN_LABEL}=true"]})
        query = urlencode({"all": "1" if all else "0", "filters": filters})
        data = self.request("GET", f"/containers/json?{query}")
        return data if isinstance(data, list) else []

    def inspect(self, container_id: str) -> dict[str, Any]:
        return self.request("GET", f"/containers/{quote(container_id, safe='')}/json")

    def logs(self, container_id: str, *, tail: int = 80) -> str:
        query = urlencode(
            {"stdout": "1", "stderr": "1", "tail": str(tail), "timestamps": "0"}
        )
        raw, _ = self.request(
            "GET",
            f"/containers/{quote(container_id, safe='')}/logs?{query}",
            raw=True,
        )
        return decode_docker_logs(raw if isinstance(raw, bytes) else b"")

    def create_container(
        self, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        query = urlencode({"name": name})
        return self.request("POST", f"/containers/create?{query}", payload=payload)

    def start(self, container_id: str) -> None:
        self.request("POST", f"/containers/{quote(container_id, safe='')}/start")

    def remove(self, container_id: str, *, force: bool = True) -> None:
        self.request(
            "DELETE",
            f"/containers/{quote(container_id, safe='')}?force={'1' if force else '0'}",
        )

    def read_archive_file(self, container_id: str, path: str) -> bytes:
        query = urlencode({"path": path})
        raw, _ = self.request(
            "GET",
            f"/containers/{quote(container_id, safe='')}/archive?{query}",
            raw=True,
        )
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as archive:
            members = [member for member in archive.getmembers() if member.isfile()]
            if not members:
                raise RetrainError(f"Fichier absent de l'archive : {path}")
            extracted = archive.extractfile(members[0])
            if extracted is None:
                raise RetrainError(f"Impossible de lire {path}")
            return extracted.read()


def decode_docker_logs(raw: bytes) -> str:
    """Décode le flux multiplexé stdout/stderr renvoyé par l'API Docker."""
    chunks: list[bytes] = []
    index = 0
    while index + 8 <= len(raw):
        stream_type = raw[index]
        if stream_type not in (0, 1, 2):
            break
        size = struct.unpack(">I", raw[index + 4 : index + 8])[0]
        start = index + 8
        end = start + size
        if end > len(raw):
            break
        chunks.append(raw[start:end])
        index = end
    if index == 0:
        return raw.decode("utf-8", errors="replace")
    return b"".join(chunks).decode("utf-8", errors="replace")


def _tail_text(value: str, max_lines: int = 40, max_chars: int = 6000) -> str:
    lines = value.splitlines()
    text_value = "\n".join(lines[-max_lines:])
    if len(text_value) > max_chars:
        text_value = text_value[-max_chars:]
    return text_value


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if not value:
        return datetime.now(UTC).replace(tzinfo=None)
    text_value = str(value).strip()
    if text_value.endswith("Z"):
        text_value = text_value[:-1] + "+00:00"
    # Docker peut renvoyer 9 chiffres de fraction de seconde.
    text_value = re.sub(r"(\.\d{6})\d+", r"\1", text_value)
    try:
        parsed = datetime.fromisoformat(text_value)
    except ValueError:
        return datetime.now(UTC).replace(tzinfo=None)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def _docker_datetime(value: Any) -> datetime | None:
    if not value or str(value).startswith("0001-01-01"):
        return None
    try:
        return _parse_datetime(value)
    except (TypeError, ValueError):
        return None


def _decimal(value: str | None, *, digits: str = "12,4") -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return Decimal(str(value).strip())
    except InvalidOperation:
        return None


def _line_terminator(raw: bytes) -> str:
    return "\r\n" if b"\r\n" in raw[:1000] else "\n"


def merge_csv_text(
    existing_text: str,
    incoming_text: str,
    *,
    key_fields: list[str],
    required_columns: list[str],
) -> tuple[str, dict[str, Any]]:
    """Fusionne un CSV incrémental dans un CSV complet en préservant l'ordre.

    Les lignes existantes dont la clé est présente dans le CSV entrant sont
    remplacées par les nouvelles lignes, les autres restent intactes.
    """
    existing_reader = csv.DictReader(io.StringIO(existing_text))
    incoming_reader = csv.DictReader(io.StringIO(incoming_text))
    existing_fields = existing_reader.fieldnames or []
    incoming_fields = incoming_reader.fieldnames or []
    missing_existing = [c for c in required_columns if c not in existing_fields]
    missing_incoming = [c for c in required_columns if c not in incoming_fields]
    if missing_existing:
        raise RetrainError(
            f"Colonnes manquantes dans le fichier existant : {missing_existing}"
        )
    if missing_incoming:
        raise RetrainError(
            f"Colonnes manquantes dans la sortie M3 : {missing_incoming}"
        )
    missing_in_row = [c for c in existing_fields if c not in incoming_fields]
    if missing_in_row:
        raise RetrainError(
            f"La sortie M3 ne contient pas les colonnes attendues : {missing_in_row}"
        )

    def row_key(row: dict[str, Any]) -> tuple[str, ...]:
        return tuple(str(row.get(field, "")).strip() for field in key_fields)

    incoming_by_key: dict[tuple[str, ...], list[dict[str, str]]] = {}
    incoming_order: list[tuple[str, ...]] = []
    for row in incoming_reader:
        key = row_key(row)
        if any(part == "" for part in key):
            continue
        if key not in incoming_by_key:
            incoming_order.append(key)
        incoming_by_key.setdefault(key, []).append(
            {field: (row.get(field) or "") for field in existing_fields}
        )
    if not incoming_by_key:
        raise RetrainError("La sortie M3 ne contient aucune ligne exploitable.")

    output_rows: list[dict[str, str]] = []
    emitted: set[tuple[str, ...]] = set()
    existing_keys: set[tuple[str, ...]] = set()
    for row in existing_reader:
        key = row_key(row)
        existing_keys.add(key)
        if key in incoming_by_key:
            if key not in emitted:
                output_rows.extend(incoming_by_key[key])
                emitted.add(key)
            continue
        output_rows.append({field: (row.get(field) or "") for field in existing_fields})
    for key in incoming_order:
        if key not in existing_keys:
            output_rows.extend(incoming_by_key[key])

    output = io.StringIO(newline="")
    writer = csv.DictWriter(
        output,
        fieldnames=existing_fields,
        lineterminator=_line_terminator(existing_text.encode("utf-8")),
    )
    writer.writeheader()
    writer.writerows(output_rows)
    return output.getvalue(), {
        "incoming_rows": sum(len(rows) for rows in incoming_by_key.values()),
        "total_rows": len(output_rows),
        "keys": [key[0] if len(key) == 1 else list(key) for key in incoming_order],
    }


def _replace_text_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)


def _rows_by_key(text_value: str, key_fields: list[str]) -> dict[tuple[str, ...], dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text_value))
    rows: dict[tuple[str, ...], dict[str, str]] = {}
    for row in reader:
        key = tuple(str(row.get(field, "")).strip() for field in key_fields)
        rows[key] = row
    return rows


def _csv_rows(text_value: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text_value)))


def _apply_database(
    db: Session,
    *,
    reference_mapping: dict[str, int],
    previsions_rows: list[dict[str, str]],
    metrics_rows: list[dict[str, str]],
) -> dict[str, int]:
    ids = sorted(set(reference_mapping.values()))
    if not ids:
        raise RetrainError("Aucun produit à mettre à jour en base.")
    ids_literal = ",".join(str(int(item)) for item in ids)
    now = datetime.now(UTC).replace(tzinfo=None)

    parsed_forecasts: list[dict[str, Any]] = []
    for row in previsions_rows:
        reference = str(row.get("id_produit") or "").strip()
        product_id = reference_mapping.get(reference)
        if product_id is None:
            continue
        quantity = _decimal(row.get("quantite_prevue"))
        if quantity is None:
            raise RetrainError(f"Quantité prévue invalide pour {reference}.")
        try:
            forecast_date = date.fromisoformat(str(row.get("date_prevue"))[:10])
        except ValueError as exc:
            raise RetrainError(
                f"Date prévue invalide pour {reference} : {row.get('date_prevue')}"
            ) from exc
        parsed_forecasts.append(
            {
                "id_produit": product_id,
                "date_prevue": forecast_date,
                "quantite_prevue": quantity,
                "borne_inf": _decimal(row.get("borne_inf")),
                "borne_sup": _decimal(row.get("borne_sup")),
                "modele": (row.get("modele") or "inconnu")[:50],
                "date_calcul": _parse_datetime(row.get("date_calcul")),
            }
        )
    if not parsed_forecasts:
        raise RetrainError("Aucune prévision exploitable pour la base.")

    parsed_evaluations: list[dict[str, Any]] = []
    for row in metrics_rows:
        reference = str(row.get("product_id") or "").strip()
        product_id = reference_mapping.get(reference)
        if product_id is None:
            continue
        parsed_evaluations.append(
            {
                "id_produit": product_id,
                "modele": (row.get("model") or "inconnu")[:50],
                "mae": _decimal(row.get("test_mae")),
                "rmse": _decimal(row.get("test_rmse")),
                "wape": _decimal(row.get("test_wape")),
                "mape": _decimal(row.get("test_mape")),
                "selectionne": True,
                "date_calcul": now,
            }
        )

    db.execute(text(f"DELETE FROM previsions WHERE id_produit IN ({ids_literal})"))
    db.execute(text(f"DELETE FROM evaluations_modeles WHERE id_produit IN ({ids_literal})"))
    if parsed_forecasts:
        db.execute(
            text(
                """
                INSERT INTO previsions
                    (id_produit, date_prevue, quantite_prevue, borne_inf,
                     borne_sup, modele, date_calcul)
                VALUES
                    (:id_produit, :date_prevue, :quantite_prevue, :borne_inf,
                     :borne_sup, :modele, :date_calcul)
                """
            ),
            parsed_forecasts,
        )
    if parsed_evaluations:
        db.execute(
            text(
                """
                INSERT INTO evaluations_modeles
                    (id_produit, modele, mae, rmse, wape, mape,
                     selectionne, date_calcul)
                VALUES
                    (:id_produit, :modele, :mae, :rmse, :wape, :mape,
                     :selectionne, :date_calcul)
                """
            ),
            parsed_evaluations,
        )
    db.commit()
    return {
        "products": len(ids),
        "previsions_rows": len(parsed_forecasts),
        "evaluations_rows": len(parsed_evaluations),
    }


def _find_applied(db: Session, container_id: str) -> dict[str, Any] | None:
    entries = db.scalars(
        select(JournalAction)
        .where(
            JournalAction.action == APPLIED_ACTION,
            JournalAction.entite == "ml_retrain",
        )
        .order_by(JournalAction.id.desc())
        .limit(30)
    ).all()
    for entry in entries:
        details = entry.details if isinstance(entry.details, dict) else {}
        if details.get("container_id") == container_id:
            return details
    return None


def _log_journal(
    db: Session,
    *,
    action: str,
    user_id: int | None,
    details: dict[str, Any],
) -> None:
    try:
        author = db.get(Utilisateur, user_id) if user_id else None
        db.add(
            JournalAction(
                id_utilisateur=author.id if author is not None else None,
                action=action,
                entite="ml_retrain",
                details=details,
            )
        )
        db.commit()
    except Exception:  # noqa: BLE001 - la journalisation ne bloque pas le job
        db.rollback()


def _config_or_unavailable(config: RetrainConfig | None = None) -> RetrainConfig:
    cfg = config or RetrainConfig.from_env()
    if not cfg.enabled:
        raise RetrainUnavailableError(
            "Le réentraînement est désactivé (ML_RETRAIN_ENABLED=false)."
        )
    if not Path(cfg.socket_path).exists():
        raise RetrainUnavailableError(
            "Socket Docker introuvable : le réentraînement n'est pas disponible."
        )
    return cfg


def _client_for(config: RetrainConfig, client: Any | None) -> Any:
    return client if client is not None else DockerUnixClient(config.socket_path)


def _container_payload(
    config: RetrainConfig, *, run_name: str, job_id: str, user_id: int | None
) -> dict[str, Any]:
    labels = {
        f"{RETRAIN_LABEL}": "true",
        f"{RETRAIN_LABEL}.job_id": job_id,
        f"{RETRAIN_LABEL}.run_name": run_name,
        f"{RETRAIN_LABEL}.requested_at": datetime.now(UTC).isoformat(),
    }
    if user_id is not None:
        labels[f"{RETRAIN_LABEL}.user_id"] = str(user_id)
    return {
        "Image": config.image,
        "Labels": labels,
        "Env": [
            "PYTHONUNBUFFERED=1",
            "MLFLOW_ENABLED=true",
            f"MLFLOW_TRACKING_URI={config.tracking_uri}",
            f"MLFLOW_EXPERIMENT={config.experiment}",
            f"MLFLOW_MODEL_ALIAS={config.alias}",
            f"MLFLOW_RUN_NAME={run_name}",
            "ML_PIPELINE_EXPORT_DIR=/output",
        ],
        "Cmd": [
            "python",
            "-m",
            "scripts.run_ml_pipeline",
            "--dataset-dir",
            "/data/dataset",
            "--export-dir",
            "/output",
        ],
        "HostConfig": {
            "NetworkMode": config.network,
            "Binds": [
                f"{config.dataset_host}:/data/dataset:ro",
                f"{config.output_host}:/output",
            ],
            "AutoRemove": False,
            "RestartPolicy": {"Name": "no"},
        },
    }


def _state(job: dict[str, Any]) -> dict[str, Any]:
    inspect = job.get("inspect") or {}
    state = inspect.get("State") or {}
    if state.get("Running"):
        return {"status": "running", "exit_code": None, "state": state}
    status_value = str(state.get("Status") or "").lower()
    if status_value in {"created", "restarting"}:
        return {"status": "running", "exit_code": None, "state": state}
    exit_code = state.get("ExitCode")
    if exit_code == 0:
        return {"status": "succeeded", "exit_code": 0, "state": state}
    return {
        "status": "failed",
        "exit_code": exit_code if isinstance(exit_code, int) else None,
        "state": state,
    }


def _payload_from_container(
    config: RetrainConfig,
    container: dict[str, Any],
    inspect: dict[str, Any],
    *,
    logs: str,
    db: Session | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    container_id = str(container.get("Id") or inspect.get("Id") or "")
    labels = container.get("Labels") or (inspect.get("Config") or {}).get("Labels") or {}
    job_id = labels.get(f"{RETRAIN_LABEL}.job_id") or container_id[:12]
    run_name = labels.get(f"{RETRAIN_LABEL}.run_name")
    if not run_name:
        for env_entry in (inspect.get("Config") or {}).get("Env") or []:
            if str(env_entry).startswith("MLFLOW_RUN_NAME="):
                run_name = str(env_entry).split("=", 1)[1]
                break
    state_info = _state({"inspect": inspect})
    state = state_info["state"]
    started = _docker_datetime(state.get("StartedAt"))
    finished = _docker_datetime(state.get("FinishedAt"))
    elapsed = None
    if started is not None:
        end = finished or datetime.now(UTC).replace(tzinfo=None)
        elapsed = max(0.0, (end - started).total_seconds())

    payload: dict[str, Any] = {
        "enabled": config.available,
        "reason": None
        if config.available
        else (
            "ML_RETRAIN_ENABLED=false"
            if not config.enabled
            else f"Socket Docker introuvable : {config.socket_path}"
        ),
        "status": state_info["status"],
        "job_id": job_id,
        "container_id": container_id,
        "container_name": str(container.get("Names", [""])[0]).lstrip("/")
        if container.get("Names")
        else None,
        "run_name": run_name,
        "started_at": started.isoformat() if started else None,
        "finished_at": finished.isoformat() if finished else None,
        "elapsed_seconds": round(elapsed, 1) if elapsed is not None else None,
        "exit_code": state_info["exit_code"],
        "logs_tail": _tail_text(logs),
        "mlflow_url": MLFLOW_PUBLIC_URL,
        "max_products": config.max_products,
        "applied": False,
        "apply": None,
        "apply_error": None,
    }
    if db is None:
        return payload

    applied_details = _find_applied(db, container_id)
    if applied_details is not None:
        payload["applied"] = True
        payload["apply"] = applied_details.get("apply")
        return payload

    if payload["status"] != "succeeded":
        return payload

    docker = _client_for(config, client)
    try:
        apply_report = apply_results(
            db,
            docker,
            container_id=container_id,
            job_id=job_id,
            user_id=_int_or_none(labels.get(f"{RETRAIN_LABEL}.user_id")),
            run_name=run_name,
        )
    except Exception as exc:  # noqa: BLE001 - l'erreur est exposée au client
        db.rollback()
        payload["status"] = "apply_failed"
        payload["apply_error"] = str(exc)
        return payload
    payload["applied"] = True
    payload["apply"] = apply_report
    return payload


def _int_or_none(value: Any) -> int | None:
    try:
        return int(str(value)) if value is not None else None
    except (TypeError, ValueError):
        return None


def _refresh_m4_in_background(token: str, base_url: str, timeout: int = 240) -> None:
    """Préchauffe M4 après application des nouvelles prévisions."""
    try:
        request = urllib.request.Request(
            f"{base_url.rstrip('/')}/api/v1/stock-intelligence/run",
            data=b"{}",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout):
            pass
    except (OSError, urllib.error.URLError, urllib.error.HTTPError):
        # M4 recalcule aussi à la demande via refresh_if_changed : un échec ici
        # n'invalide pas l'application des prévisions.
        return


def _schedule_m4_refresh(db: Session, user_id: int | None) -> None:
    if user_id is None:
        return
    author = db.get(Utilisateur, user_id)
    if author is None:
        return
    try:
        token = create_token(author.id, author.email, author.role)
    except Exception:  # noqa: BLE001 - SECRET_KEY absente en test/mode dégradé
        return
    base_url = os.getenv("M4_API_URL", "http://stock_m4:8001")
    thread = threading.Thread(
        target=_refresh_m4_in_background,
        args=(token, base_url),
        name="m4-refresh-after-retrain",
        daemon=True,
    )
    thread.start()


def _latest_container(client: Any) -> dict[str, Any] | None:
    containers = client.list_containers(all=True)
    if not containers:
        return None
    return max(containers, key=lambda item: int(item.get("Created") or 0))


def apply_results(
    db: Session,
    client: Any,
    *,
    container_id: str,
    job_id: str,
    user_id: int | None,
    run_name: str | None,
) -> dict[str, Any]:
    """Fusionne les artefacts du conteneur dans les résultats M1 et PostgreSQL."""
    with _APPLY_LOCK:
        already = _find_applied(db, container_id)
        if already is not None:
            return already.get("apply") or {}

        previsions_text = client.read_archive_file(
            container_id, "/output/results/previsions_m4.csv"
        ).decode("utf-8-sig")
        metrics_text = client.read_archive_file(
            container_id, "/output/results/metrics.csv"
        ).decode("utf-8-sig")
        incoming_previsions = _csv_rows(previsions_text)
        incoming_metrics = _csv_rows(metrics_text)
        if not incoming_previsions:
            raise RetrainError("Le fichier previsions_m4.csv produit est vide.")
        if not incoming_metrics:
            raise RetrainError("Le fichier metrics.csv produit est vide.")
        trained_refs = sorted(
            {
                str(row.get("id_produit") or "").strip()
                for row in incoming_previsions
                if str(row.get("id_produit") or "").strip()
            }
        )
        metrics_refs = {
            str(row.get("product_id") or "").strip()
            for row in incoming_metrics
            if str(row.get("product_id") or "").strip()
        }
        if not trained_refs:
            raise RetrainError("Aucun produit dans les prévisions produites.")
        if metrics_refs != set(trained_refs):
            raise RetrainError(
                "Incohérence entre les produits des prévisions et des métriques."
            )

        mapping: dict[str, int] = {}
        for row in db.execute(text("SELECT id, reference FROM produits")).all():
            mapping.setdefault(str(row[1]), int(row[0]))
        unknown = [ref for ref in trained_refs if ref not in mapping]
        if unknown:
            raise RetrainError(f"Produits inconnus dans PostgreSQL : {unknown}")

        directory = results_dir()
        previsions_path = directory / "previsions_m4.csv"
        metrics_path = directory / "metrics.csv"
        if not previsions_path.exists() or not metrics_path.exists():
            raise RetrainError(
                f"Résultats M1 introuvables dans le volume de résultats : {directory}"
            )
        existing_previsions = previsions_path.read_bytes().decode("utf-8-sig")
        existing_metrics = metrics_path.read_bytes().decode("utf-8-sig")
        merged_previsions, previsions_report = merge_csv_text(
            existing_previsions,
            previsions_text,
            key_fields=["id_produit", "date_prevue"],
            required_columns=PREVISIONS_COLUMNS,
        )
        merged_metrics, metrics_report = merge_csv_text(
            existing_metrics,
            metrics_text,
            key_fields=["product_id"],
            required_columns=METRICS_COLUMNS,
        )
        _replace_text_file(previsions_path, merged_previsions)
        _replace_text_file(metrics_path, merged_metrics)

        new_previsions = [
            row
            for row in _csv_rows(merged_previsions)
            if str(row.get("id_produit") or "").strip() in set(trained_refs)
        ]
        new_metrics = [
            row
            for row in _csv_rows(merged_metrics)
            if str(row.get("product_id") or "").strip() in set(trained_refs)
        ]
        db_report = _apply_database(
            db,
            reference_mapping={
                ref: mapping[ref] for ref in trained_refs if ref in mapping
            },
            previsions_rows=new_previsions,
            metrics_rows=new_metrics,
        )
        report = {
            "applied_at": datetime.now(UTC).isoformat(),
            "container_id": container_id,
            "job_id": job_id,
            "run_name": run_name,
            "products": trained_refs,
            "previsions_rows": db_report["previsions_rows"],
            "evaluations_rows": db_report["evaluations_rows"],
            "previsions_total_rows": previsions_report["total_rows"],
            "metrics_total_rows": metrics_report["total_rows"],
            "m4_refresh": "recalcul M4 lancé en arrière-plan",
        }
        _log_journal(
            db,
            action=APPLIED_ACTION,
            user_id=user_id,
            details={"container_id": container_id, "job_id": job_id, "apply": report},
        )
        _schedule_m4_refresh(db, user_id)
        return report


def get_status(
    *,
    db: Session | None = None,
    config: RetrainConfig | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """Retourne l'état du dernier réentraînement et applique ses résultats."""
    cfg = config or RetrainConfig.from_env()
    base: dict[str, Any] = {
        "enabled": cfg.available,
        "reason": None
        if cfg.available
        else (
            "ML_RETRAIN_ENABLED=false"
            if not cfg.enabled
            else f"Socket Docker introuvable : {cfg.socket_path}"
        ),
        "status": "never",
        "job_id": None,
        "container_id": None,
        "container_name": None,
        "run_name": None,
        "started_at": None,
        "finished_at": None,
        "elapsed_seconds": None,
        "exit_code": None,
        "logs_tail": "",
        "mlflow_url": MLFLOW_PUBLIC_URL,
        "max_products": cfg.max_products,
        "applied": False,
        "apply": None,
        "apply_error": None,
    }
    if not cfg.enabled or not Path(cfg.socket_path).exists():
        return base
    docker = _client_for(cfg, client)
    try:
        latest = _latest_container(docker)
        if latest is None:
            return base
        inspect = docker.inspect(str(latest.get("Id")))
        logs = docker.logs(str(latest.get("Id")))
    except RetrainError as exc:
        base["reason"] = str(exc)
        return base
    return _payload_from_container(
        cfg,
        latest,
        inspect,
        logs=logs,
        db=db,
        client=docker,
    )


def start_retrain(
    *,
    db: Session,
    user_id: int | None,
    config: RetrainConfig | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """Lance un conteneur de réentraînement M3 en arrière-plan."""
    cfg = _config_or_unavailable(config)
    docker = _client_for(cfg, client)
    existing = docker.list_containers(all=True)
    running: list[dict[str, Any]] = []
    for container in existing:
        container_id = str(container.get("Id") or "")
        if not container_id:
            continue
        try:
            inspect = docker.inspect(container_id)
        except RetrainError:
            continue
        if (inspect.get("State") or {}).get("Running"):
            running.append(container)
    if running:
        raise RetrainBusyError("Un réentraînement est déjà en cours.")

    for container in existing:
        container_id = str(container.get("Id") or "")
        if container_id:
            try:
                docker.remove(container_id, force=True)
            except RetrainError:
                continue

    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run_name = f"app-retrain-{timestamp}"
    job_id = uuid.uuid4().hex[:8]
    container_name = f"stock_retrain_{timestamp}_{job_id}"
    payload = _container_payload(
        cfg, run_name=run_name, job_id=job_id, user_id=user_id
    )
    created = docker.create_container(container_name, payload)
    container_id = str(created.get("Id") or "")
    if not container_id:
        raise RetrainError("Création du conteneur de réentraînement impossible.")
    try:
        docker.start(container_id)
    except RetrainError:
        try:
            docker.remove(container_id, force=True)
        except RetrainError:
            pass
        raise
    _log_journal(
        db,
        action=START_ACTION,
        user_id=user_id,
        details={
            "job_id": job_id,
            "container_id": container_id,
            "container_name": container_name,
            "run_name": run_name,
            "image": cfg.image,
            "network": cfg.network,
            "products_limit": cfg.max_products,
        },
    )
    return {
        "job_id": job_id,
        "container_id": container_id,
        "container_name": container_name,
        "run_name": run_name,
        "status": "running",
        "started_at": datetime.now(UTC).isoformat(),
        "max_products": cfg.max_products,
        "mlflow_url": MLFLOW_PUBLIC_URL,
    }

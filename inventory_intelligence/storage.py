"""Acces PostgreSQL pour le module Stock Intelligence (M4).

Deux objets sont fournis :

* ``PostgresRepository`` : lecture du catalogue, des mouvements/demandes et des
  previsions importes en base par ``scripts/import_dataset.py``. Les donnees
  sont chargees en memoire par instantane et rechargees lorsque la base change
  (version calculee a partir des compteurs/dates), ce qui evite un chargement
  complet a chaque requete HTTP.
* ``PostgresStateStore`` : persistance des alertes, recommandations et
  parametres M4 dans les tables ``alertes``, ``recommandations`` et
  ``parametres_m4``. Les objets M4 complets sont conserves dans la colonne
  JSONB ``donnees`` en plus des colonnes relationnelles filtrables.

La demande journaliere respecte la strategie hybride M2 :

1. produits presents dans ``produits_demande_nettoyee`` -> demande nettoyee
   ``demandes_journalieres`` (training_data.csv) ;
2. autres produits -> sorties brutes regroupees par jour depuis ``mouvements``.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any

from inventory_intelligence.schemas import (
    Alert,
    AlertLevel,
    AlertStatus,
    AlertType,
    ForecastPoint,
    Movement,
    MovementType,
    Product,
    Recommendation,
    RecommendationStatus,
    Urgency,
)

ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_URL: str | None = None


def normalize_database_url(url: str) -> str:
    return url.replace("postgresql+psycopg2://", "postgresql://", 1)


def database_url_from_env(url: str | None = None) -> str:
    """Retourne l'URL PostgreSQL (argument, puis DATABASE_URL du .env)."""
    global _DEFAULT_URL
    if url:
        return normalize_database_url(url)
    env_url = os.getenv("DATABASE_URL")
    if env_url:
        return normalize_database_url(env_url)
    if _DEFAULT_URL is None:
        try:
            from dotenv import load_dotenv

            load_dotenv(ROOT / ".env")
        except ImportError:  # pragma: no cover - dotenv est une dependance runtime
            pass
        _DEFAULT_URL = os.getenv("DATABASE_URL", "")
    if not _DEFAULT_URL:
        raise RuntimeError(
            "DATABASE_URL non configure : renseignez-le dans l'environnement ou .env."
        )
    return normalize_database_url(_DEFAULT_URL)


@contextmanager
def _connect(url: str) -> Iterator[Any]:
    import psycopg2

    conn = psycopg2.connect(url, connect_timeout=10)
    try:
        yield conn
    finally:
        conn.close()


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


class PostgresRepository:
    """Implementation PostgreSQL du protocole ``DataRepository``."""

    def __init__(
        self,
        database_url: str | None = None,
        *,
        demand_source: str = "auto",
    ) -> None:
        if demand_source not in {"auto", "training", "raw"}:
            raise ValueError(f"Source de demande inconnue : {demand_source!r}")
        self.database_url = database_url_from_env(database_url)
        self.demand_source = demand_source
        self._lock = threading.RLock()
        self._version: tuple | None = None
        self._products: list[Product] = []
        self._products_by_id: dict[str, Product] = {}
        self._movements_by_product: dict[str, list[Movement]] = {}
        self._forecasts_by_product: dict[str, list[ForecastPoint]] = {}
        self._as_of: date | None = None
        self._stats: dict[str, Any] = {}
        self.refresh(force=True)

    # ------------------------------------------------------------------
    # Version / rechargement
    # ------------------------------------------------------------------
    def data_version(self) -> tuple:
        with _connect(self.database_url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM produits),
                    (SELECT COALESCE(MAX(id), 0) FROM produits),
                    (SELECT COALESCE(MAX(date_modification), TIMESTAMP 'epoch')
                       FROM produits),
                    (SELECT COUNT(*) FROM mouvements),
                    (SELECT COALESCE(MAX(id), 0) FROM mouvements),
                    (SELECT COUNT(*) FROM demandes_journalieres),
                    (SELECT COUNT(*) FROM produits_demande_nettoyee),
                    (SELECT COUNT(*) FROM previsions),
                    (SELECT COALESCE(MAX(date_calcul), TIMESTAMP 'epoch')
                       FROM previsions)
                """
            )
            return tuple(cur.fetchone())

    def refresh(self, force: bool = False) -> bool:
        """Recharge l'instantane si la base a change (ou si ``force``)."""
        with self._lock:
            version = self.data_version()
            if not force and self._version == version:
                return False

            with _connect(self.database_url) as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT p.id, p.reference, p.designation,
                           COALESCE(c.nom, 'NON_CLASSE') AS categorie,
                           p.id_fournisseur, f.nom AS fournisseur,
                           p.prix_unitaire, p.delai_livraison, p.stock_actuel,
                           p.stock_max, p.stock_securite, p.point_commande,
                           p.seuils_manuels, p.archive
                    FROM produits p
                    LEFT JOIN categories c ON c.id = p.id_categorie
                    LEFT JOIN fournisseurs f ON f.id = p.id_fournisseur
                    ORDER BY p.reference
                    """
                )
                products: list[Product] = []
                for row in cur.fetchall():
                    (
                        _id, reference, designation, category, id_fournisseur,
                        fournisseur, prix, delai, stock, stock_max, stock_securite,
                        point_commande, seuils_manuels, archive,
                    ) = row
                    products.append(
                        Product.model_construct(
                            id=reference,
                            reference=reference,
                            designation=designation,
                            category=category,
                            supplier_id=str(id_fournisseur) if id_fournisseur is not None else None,
                            supplier_name=fournisseur,
                            unit_price=float(prix),
                            lead_time_days=int(delai),
                            lead_time_std_days=None,
                            current_stock=float(stock),
                            on_order_qty=0.0,
                            max_stock=float(stock_max) if stock_max is not None else None,
                            ordering_cost=None,
                            holding_rate=None,
                            service_level=None,
                            min_order_qty=None,
                            pack_size=None,
                            active=not bool(archive),
                            stock_securite=float(stock_securite),
                            point_commande=float(point_commande),
                            seuils_manuels=bool(seuils_manuels),
                        )
                    )

                movements_rows = self._load_demand(cur)

                cur.execute(
                    """
                    SELECT DISTINCT ON (f.id_produit, f.date_prevue)
                           p.reference, f.date_prevue, f.quantite_prevue,
                           f.borne_inf, f.borne_sup, f.modele
                    FROM previsions f
                    JOIN produits p ON p.id = f.id_produit
                    WHERE p.archive = FALSE
                    ORDER BY f.id_produit, f.date_prevue, f.date_calcul DESC, f.id DESC
                    """
                )
                forecasts_by_product: dict[str, list[ForecastPoint]] = {}
                forecasts_total = 0
                for reference, day, quantity, lower, upper, model in cur.fetchall():
                    forecasts_by_product.setdefault(reference, []).append(
                        ForecastPoint.model_construct(
                            product_id=reference,
                            date=day,
                            quantity=float(quantity),
                            lower=float(lower) if lower is not None else None,
                            upper=float(upper) if upper is not None else None,
                            model=model,
                        )
                    )
                    forecasts_total += 1

                cur.execute("SELECT MAX(date_mouvement)::date FROM mouvements")
                as_of = cur.fetchone()[0]

            movements_by_product: dict[str, list[Movement]] = {}
            for reference, day, quantity in movements_rows:
                movements_by_product.setdefault(reference, []).append(
                    Movement.model_construct(
                        id=None,
                        product_id=reference,
                        type=MovementType.SORTIE,
                        quantity=float(quantity),
                        date=day,
                        comment=None,
                    )
                )

            self._products = products
            self._products_by_id = {product.id: product for product in products}
            self._movements_by_product = movements_by_product
            self._forecasts_by_product = forecasts_by_product
            self._as_of = as_of
            self._stats = {
                "products_total": len(products),
                "products_active": sum(1 for p in products if p.active),
                "products_with_history": len(movements_by_product),
                "movements_total": len(movements_rows),
                "forecasts_total": forecasts_total,
                "as_of": as_of.isoformat() if as_of else None,
                "demand_source": self._resolved_demand_source(),
                "source": "postgresql",
            }
            self._version = version
            return True

    def _load_demand(self, cur: Any) -> list[tuple[str, date, float]]:
        mode = self.demand_source
        raw_cte = """
            raw AS (
                SELECT p.reference, m.date_mouvement::date AS day, SUM(m.quantite) AS qty
                FROM mouvements m
                JOIN produits p ON p.id = m.id_produit
                WHERE m.type = 'sortie'
                  AND p.archive = FALSE
                  {raw_filter}
                GROUP BY p.reference, m.date_mouvement::date
            )
        """
        cleaned_select = """
            SELECT p.reference, d.date_demande, d.quantite
            FROM demandes_journalieres d
            JOIN produits p ON p.id = d.id_produit
            JOIN produits_demande_nettoyee pd ON pd.id_produit = p.id
            WHERE p.archive = FALSE
        """
        if mode == "training":
            cur.execute(cleaned_select)
        elif mode == "raw":
            cur.execute(
                "WITH " + raw_cte.format(raw_filter="")
                + " SELECT reference, day, qty FROM raw ORDER BY reference, day"
            )
        else:
            cur.execute(
                "WITH " + raw_cte.format(
                    raw_filter="AND NOT EXISTS (SELECT 1 FROM produits_demande_nettoyee pd "
                    "WHERE pd.id_produit = m.id_produit)"
                )
                + " SELECT reference, day, qty FROM raw "
                + "UNION ALL "
                + cleaned_select
                + " ORDER BY 1, 2"
            )
        return [(row[0], row[1], row[2]) for row in cur.fetchall()]

    def _resolved_demand_source(self) -> str:
        with _connect(self.database_url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM produits_demande_nettoyee),
                    (SELECT COUNT(DISTINCT m.id_produit) FROM mouvements m
                     WHERE m.type = 'sortie'
                       AND NOT EXISTS (SELECT 1 FROM produits_demande_nettoyee pd
                                       WHERE pd.id_produit = m.id_produit))
                """
            )
            cleaned, fallback = cur.fetchone()
        if self.demand_source == "training":
            return "training" if cleaned else "none"
        if self.demand_source == "raw":
            return "raw"
        if cleaned and fallback:
            return "hybrid"
        if cleaned:
            return "training"
        return "raw"

    # ------------------------------------------------------------------
    # Lectures (contrat DataRepository)
    # ------------------------------------------------------------------
    def products(self) -> list[Product]:
        return list(self._products)

    def product(self, product_id: str) -> Product | None:
        return self._products_by_id.get(product_id)

    def products_by_id(self) -> dict[str, Product]:
        return dict(self._products_by_id)

    def movements(self, product_id: str | None = None) -> list[Movement]:
        if product_id is None:
            return [m for rows in self._movements_by_product.values() for m in rows]
        return list(self._movements_by_product.get(product_id, ()))

    def forecasts(self, product_id: str | None = None) -> list[ForecastPoint]:
        if product_id is None:
            return [f for rows in self._forecasts_by_product.values() for f in rows]
        return list(self._forecasts_by_product.get(product_id, ()))

    def default_as_of(self) -> date | None:
        return self._as_of

    def stats(self) -> dict[str, Any]:
        return dict(self._stats)

    # ------------------------------------------------------------------
    # Ecritures des seuils calcules par M4
    # ------------------------------------------------------------------
    def save_product_thresholds(self, updates: list[tuple[str, float, float]]) -> int:
        """Ecrit stock_securite / point_commande pour les produits non manuels."""
        if not updates:
            return 0
        from psycopg2.extras import execute_values

        values = [(ref, round(ss, 2), round(rop, 2)) for ref, ss, rop in updates]
        with _connect(self.database_url) as conn, conn.cursor() as cur:
            execute_values(
                cur,
                """
                UPDATE produits p
                   SET stock_securite = v.ss,
                       point_commande = v.rop,
                       stock_max = CASE
                           WHEN p.stock_max IS NOT NULL AND p.stock_max < v.rop THEN v.rop
                           ELSE p.stock_max
                       END
                  FROM (VALUES %s) AS v(reference, ss, rop)
                 WHERE p.reference = v.reference
                   AND p.archive = FALSE
                   AND p.seuils_manuels = FALSE
                   AND (p.stock_securite IS DISTINCT FROM v.ss
                        OR p.point_commande IS DISTINCT FROM v.rop)
                """,
                values,
                template="(%s, %s::numeric, %s::numeric)",
            )
            updated = cur.rowcount
            conn.commit()
        return updated

    def mark_synced(self) -> None:
        """Met a jour la version connue apres une ecriture declenchee par M4."""
        self._version = self.data_version()


class PostgresStateStore:
    """Persistance des alertes, recommandations et parametres M4."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url_from_env(database_url)

    # ------------------------------------------------------------------
    # Alertes
    # ------------------------------------------------------------------
    def load_alerts(self) -> list[Alert]:
        with _connect(self.database_url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT a.id_externe, a.donnees, a.type, a.niveau, a.message,
                       a.justification, a.priorite, a.metrics, a.statut,
                       a.date_alerte, a.date_mise_a_jour, a.date_resolution,
                       p.reference, p.designation, p.id_fournisseur
                FROM alertes a
                JOIN produits p ON p.id = a.id_produit
                ORDER BY a.priorite DESC, a.id
                """
            )
            rows = cur.fetchall()
        alerts: list[Alert] = []
        for row in rows:
            (
                ext_id, donnees, type_, niveau, message, justification, priorite,
                metrics, statut, date_alerte, date_maj, date_resolution,
                reference, designation, id_fournisseur,
            ) = row
            if donnees:
                try:
                    alerts.append(Alert.model_validate(donnees))
                    continue
                except Exception:  # noqa: BLE001 - retombe sur les colonnes
                    pass
            alerts.append(
                Alert(
                    id=ext_id,
                    product_id=reference,
                    product_reference=reference,
                    product_name=designation,
                    supplier_id=str(id_fournisseur) if id_fournisseur is not None else None,
                    type=AlertType(str(type_).upper()),
                    level=AlertLevel(str(niveau).upper()),
                    message=message,
                    justification=justification or "",
                    priority_score=float(priorite or 0),
                    metrics=metrics or {},
                    status=AlertStatus(str(statut).upper()),
                    created_at=date_alerte,
                    updated_at=date_maj,
                    resolved_at=date_resolution,
                    history=[],
                )
            )
        return alerts

    def save_alerts(self, alerts: list[Alert]) -> None:
        if not alerts:
            return
        from psycopg2.extras import Json

        with _connect(self.database_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT reference, id FROM produits")
            product_ids = {reference: product_id for reference, product_id in cur.fetchall()}
            rows = []
            for alert in alerts:
                product_id = product_ids.get(alert.product_reference) or product_ids.get(alert.product_id)
                if product_id is None:
                    continue
                rows.append(
                    (
                        alert.id,
                        product_id,
                        alert.type.value.lower(),
                        alert.level.value.lower(),
                        alert.message,
                        alert.justification,
                        round(float(alert.priority_score), 1),
                        Json(alert.metrics),
                        Json(alert.model_dump(mode="json")),
                        alert.created_at,
                        alert.updated_at,
                        alert.resolved_at,
                        alert.status.value.lower(),
                    )
                )
            if not rows:
                return
            from psycopg2.extras import execute_values

            execute_values(
                cur,
                """
                INSERT INTO alertes (
                    id_externe, id_produit, type, niveau, message, justification,
                    priorite, metrics, donnees, date_alerte, date_mise_a_jour,
                    date_resolution, statut
                ) VALUES %s
                ON CONFLICT (id_externe) DO UPDATE SET
                    id_produit = EXCLUDED.id_produit,
                    type = EXCLUDED.type,
                    niveau = EXCLUDED.niveau,
                    message = EXCLUDED.message,
                    justification = EXCLUDED.justification,
                    priorite = EXCLUDED.priorite,
                    metrics = EXCLUDED.metrics,
                    donnees = EXCLUDED.donnees,
                    date_mise_a_jour = EXCLUDED.date_mise_a_jour,
                    date_resolution = EXCLUDED.date_resolution,
                    statut = EXCLUDED.statut
                """,
                rows,
                template="(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                page_size=500,
            )
            conn.commit()

    # ------------------------------------------------------------------
    # Recommandations
    # ------------------------------------------------------------------
    def load_recommendations(self) -> list[Recommendation]:
        with _connect(self.database_url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.id_externe, r.donnees, r.quantite, r.quantite_validee,
                       r.date_commande, r.urgence, r.methode, r.justification,
                       r.statut, r.date_creation, r.date_decision,
                       r.date_mise_a_jour, r.id_valideur,
                       p.reference, p.designation,
                       COALESCE(r.id_fournisseur, p.id_fournisseur),
                       f.nom
                FROM recommandations r
                JOIN produits p ON p.id = r.id_produit
                LEFT JOIN fournisseurs f ON f.id = COALESCE(r.id_fournisseur, p.id_fournisseur)
                ORDER BY r.date_commande, r.id
                """
            )
            rows = cur.fetchall()
        recommendations: list[Recommendation] = []
        for row in rows:
            (
                ext_id, donnees, quantite, quantite_validee, date_commande,
                urgence, methode, justification, statut, date_creation,
                date_decision, date_maj, id_valideur, reference, designation,
                id_fournisseur, fournisseur,
            ) = row
            if donnees:
                try:
                    recommendations.append(Recommendation.model_validate(donnees))
                    continue
                except Exception:  # noqa: BLE001 - retombe sur les colonnes
                    pass
            urgency_raw = str(urgence or "planifiee").upper()
            try:
                urgency = Urgency(urgency_raw)
            except ValueError:
                urgency = Urgency.PLANIFIEE
            recommendations.append(
                Recommendation(
                    id=ext_id,
                    product_id=reference,
                    product_reference=reference,
                    product_name=designation,
                    supplier_id=str(id_fournisseur) if id_fournisseur is not None else None,
                    supplier_name=fournisseur,
                    status=RecommendationStatus(str(statut).upper()),
                    urgency=urgency,
                    recommended_quantity=float(quantite),
                    min_order_qty=1.0,
                    pack_size=1,
                    order_date=date_commande,
                    expected_stockout_date=None,
                    coverage_after_delivery_days=None,
                    estimated_cost=0.0,
                    eoq=None,
                    justification=justification or "",
                    explanation={},
                    validated_quantity=float(quantite_validee) if quantite_validee is not None else None,
                    validated_order_date=date_decision.date() if date_decision else None,
                    validated_by=id_valideur,
                    comment=None,
                    created_at=date_creation,
                    updated_at=date_maj,
                    history=[],
                )
            )
        return recommendations

    def save_recommendations(self, recommendations: list[Recommendation]) -> None:
        if not recommendations:
            return
        from psycopg2.extras import Json, execute_values

        with _connect(self.database_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT reference, id, id_fournisseur FROM produits")
            product_map = {
                reference: (product_id, id_fournisseur)
                for reference, product_id, id_fournisseur in cur.fetchall()
            }
            cur.execute("SELECT id, nom FROM fournisseurs")
            suppliers = cur.fetchall()
            supplier_ids = {supplier_id for supplier_id, _ in suppliers}
            supplier_by_name = {name: supplier_id for supplier_id, name in suppliers}

            urgency_priority = {
                Urgency.IMMEDIATE: 1,
                Urgency.CETTE_SEMAINE: 2,
                Urgency.PLANIFIEE: 3,
            }
            rows = []
            for rec in recommendations:
                entry = product_map.get(rec.product_reference) or product_map.get(rec.product_id)
                if entry is None:
                    continue
                product_id, default_supplier_id = entry
                supplier_id: int | None = None
                if rec.supplier_id is not None:
                    try:
                        candidate = int(rec.supplier_id)
                    except (TypeError, ValueError):
                        candidate = None
                    if candidate in supplier_ids:
                        supplier_id = candidate
                if supplier_id is None and rec.supplier_id is None and default_supplier_id is not None:
                    supplier_id = default_supplier_id
                if supplier_id is None and rec.supplier_name:
                    supplier_id = supplier_by_name.get(rec.supplier_name)
                decided = rec.status in {
                    RecommendationStatus.VALIDEE,
                    RecommendationStatus.MODIFIEE,
                    RecommendationStatus.REJETEE,
                }
                rows.append(
                    (
                        rec.id,
                        product_id,
                        supplier_id,
                        round(float(rec.recommended_quantity), 2),
                        round(float(rec.validated_quantity), 2)
                        if rec.validated_quantity is not None
                        else None,
                        rec.order_date,
                        urgency_priority.get(rec.urgency, 3),
                        rec.urgency.value.lower(),
                        "eoq",
                        rec.justification,
                        rec.status.value.lower(),
                        rec.validated_by,
                        rec.created_at,
                        rec.updated_at if decided else None,
                        rec.updated_at,
                        Json(rec.model_dump(mode="json")),
                    )
                )
            if not rows:
                return
            execute_values(
                cur,
                """
                INSERT INTO recommandations (
                    id_externe, id_produit, id_fournisseur, quantite,
                    quantite_validee, date_commande, priorite, urgence, methode,
                    justification, statut, id_valideur, date_creation,
                    date_decision, date_mise_a_jour, donnees
                ) VALUES %s
                ON CONFLICT (id_externe) DO UPDATE SET
                    id_produit = EXCLUDED.id_produit,
                    id_fournisseur = EXCLUDED.id_fournisseur,
                    quantite = EXCLUDED.quantite,
                    quantite_validee = EXCLUDED.quantite_validee,
                    date_commande = EXCLUDED.date_commande,
                    priorite = EXCLUDED.priorite,
                    urgence = EXCLUDED.urgence,
                    methode = EXCLUDED.methode,
                    justification = EXCLUDED.justification,
                    statut = EXCLUDED.statut,
                    id_valideur = EXCLUDED.id_valideur,
                    date_decision = EXCLUDED.date_decision,
                    date_mise_a_jour = EXCLUDED.date_mise_a_jour,
                    donnees = EXCLUDED.donnees
                """,
                rows,
                template=(
                    "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                ),
                page_size=500,
            )
            conn.commit()

    # ------------------------------------------------------------------
    # Parametres M4
    # ------------------------------------------------------------------
    def load_settings(self) -> dict[str, Any] | None:
        with _connect(self.database_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT seuils FROM parametres_m4 WHERE id = 1")
            row = cur.fetchone()
        if row is None or not isinstance(row[0], dict):
            return None
        return dict(row[0])

    def save_settings(self, settings: dict[str, Any], user_id: int | None = None) -> None:
        from psycopg2.extras import Json

        with _connect(self.database_url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO parametres_m4 (id, seuils, date_modification, id_utilisateur)
                VALUES (1, %s, NOW(), %s)
                ON CONFLICT (id) DO UPDATE SET
                    seuils = EXCLUDED.seuils,
                    date_modification = NOW(),
                    id_utilisateur = EXCLUDED.id_utilisateur
                """,
                (Json(settings), user_id),
            )
            conn.commit()

    def log_action(
        self,
        user_id: int | None,
        action: str,
        entity: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Journalise une action M4 dans le journal partage (F28)."""
        from psycopg2.extras import Json

        with _connect(self.database_url) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO journal_actions (id_utilisateur, action, entite, details)
                VALUES (%s, %s, %s, %s)
                """,
                (user_id, action[:50], entity[:50], Json(details or {})),
            )
            conn.commit()

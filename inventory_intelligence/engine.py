"""Orchestrateur du module Stock Intelligence (M4).

``StockIntelligenceEngine`` enchaine :

1. analyse de chaque produit actif (M4.1 - M4.5) ;
2. generation/reconciliation des alertes (M4.6, M4.8, M4.9) ;
3. generation/reconciliation des recommandations (M4.7) ;
4. calcul des KPI du tableau de bord (F22).

En production, le moteur s'appuie sur ``PostgresRepository`` et
``PostgresStateStore`` : les alertes, recommandations et parametres sont
persistes dans PostgreSQL et les seuils calcules sont ecrits sur les produits
non manuels (``seuils_manuels = FALSE``). Sans store, le moteur reste
utilisable en memoire pour les tests.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, date, datetime
from typing import Any

from inventory_intelligence.alert_engine import build_alert, sort_alerts
from inventory_intelligence.config import Thresholds
from inventory_intelligence.errors import InvalidTransitionError, NotFoundError
from inventory_intelligence.replenishment import (
    build_recommendation,
    group_by_supplier,
    recommendations_to_csv,
)
from inventory_intelligence.repository import DataRepository, StateStore
from inventory_intelligence.schemas import (
    Alert,
    AlertLevel,
    AlertStatus,
    Kpis,
    ProductAnalysis,
    Recommendation,
    RecommendationStatus,
    RunResult,
    StockStatus,
    SupplierOrderGroup,
)
from inventory_intelligence.stock_analysis import analyze_product


def _alert_signature(alert: Alert) -> tuple:
    return (
        alert.type,
        alert.level,
        alert.message,
        alert.justification,
        round(float(alert.priority_score), 1),
        alert.metrics,
        alert.supplier_id,
        alert.product_name,
    )


def _recommendation_signature(rec: Recommendation) -> tuple:
    return (
        round(float(rec.recommended_quantity), 2),
        rec.order_date,
        rec.urgency,
        round(float(rec.estimated_cost), 2),
        rec.justification,
        rec.supplier_id,
        rec.supplier_name,
        rec.product_name,
        rec.explanation,
        rec.expected_stockout_date,
        rec.coverage_after_delivery_days,
        rec.eoq,
        rec.min_order_qty,
        rec.pack_size,
        rec.link_alert_id,
    )


class StockIntelligenceEngine:
    def __init__(
        self,
        repository: DataRepository,
        thresholds: Thresholds | None = None,
        clock: Callable[[], datetime] | None = None,
        *,
        store: StateStore | None = None,
    ) -> None:
        self.repository = repository
        self.store = store
        if thresholds is None and store is not None:
            saved = store.load_settings()
            if saved:
                try:
                    thresholds = Thresholds.from_overrides(**saved)
                except (TypeError, ValueError):
                    thresholds = None
        self.thresholds = thresholds or Thresholds()
        self._clock = clock or (lambda: datetime.now(UTC))

        self._analyses: dict[str, ProductAnalysis] = {}
        self._alerts: dict[str, Alert] = {}
        self._recommendations: dict[str, Recommendation] = {}
        self._as_of: date | None = None
        self._requested_as_of: date | None = None
        self._repository_version: Any = None
        self._dirty_alerts: set[str] = set()
        self._dirty_recommendations: set[str] = set()

        if store is not None:
            self._alerts = {alert.id: alert for alert in store.load_alerts()}
            self._recommendations = {
                recommendation.id: recommendation
                for recommendation in store.load_recommendations()
            }

    # ------------------------------------------------------------------
    # Execution / synchronisation avec la base
    # ------------------------------------------------------------------
    def _default_as_of(self) -> date:
        provider = getattr(self.repository, "default_as_of", None)
        if callable(provider):
            value = provider()
            if value is not None:
                return value
        return date.today()

    def run(self, as_of: date | None = None) -> RunResult:
        """Recalcule analyses, alertes, recommandations et KPI."""
        refresh = getattr(self.repository, "refresh", None)
        if callable(refresh):
            refresh()

        self._requested_as_of = as_of
        as_of = as_of or self._default_as_of()
        now = self._clock()
        self._as_of = as_of
        self._dirty_alerts.clear()
        self._dirty_recommendations.clear()

        products = [p for p in self.repository.products() if p.active]
        analyses = [
            analyze_product(
                product=product,
                movements=self.repository.movements(product.id),
                forecasts=self.repository.forecasts(product.id),
                thresholds=self.thresholds,
                as_of=as_of,
            )
            for product in products
        ]
        self._analyses = {a.product_id: a for a in analyses}

        alerts = self._sync_alerts(analyses, now)
        recommendations = self._sync_recommendations(analyses, now)
        self._persist_pending()
        self._save_computed_thresholds(analyses)
        kpis = self._compute_kpis(as_of)

        version_fn = getattr(self.repository, "data_version", None)
        if callable(version_fn):
            self._repository_version = version_fn()

        return RunResult(
            as_of=as_of,
            analyses=analyses,
            alerts=alerts,
            recommendations=recommendations,
            kpis=kpis,
        )

    def _ensure_run(self) -> None:
        if self._as_of is None:
            self.run()
        else:
            self.refresh_if_changed()

    def refresh_if_changed(self) -> bool:
        """Recharge les donnees et recalcule si PostgreSQL a change."""
        repository = self.repository
        version_fn = getattr(repository, "data_version", None)
        refresh = getattr(repository, "refresh", None)
        if not callable(version_fn) or not callable(refresh):
            return False
        current = version_fn()
        if current == self._repository_version:
            return False
        if not refresh():
            return False
        self.run(as_of=self._requested_as_of)
        return True

    def _save_computed_thresholds(self, analyses: list[ProductAnalysis]) -> None:
        save = getattr(self.repository, "save_product_thresholds", None)
        if not callable(save):
            return
        products = self.repository.products_by_id()
        updates = [
            (a.product_id, a.safety_stock, a.reorder_point)
            for a in analyses
            if a.product_id in products and not products[a.product_id].seuils_manuels
        ]
        if updates:
            save(updates)
        mark_synced = getattr(self.repository, "mark_synced", None)
        if callable(mark_synced):
            mark_synced()

    def _persist_pending(self) -> None:
        if self.store is None:
            self._dirty_alerts.clear()
            self._dirty_recommendations.clear()
            return
        if self._dirty_alerts:
            alerts = [
                self._alerts[alert_id]
                for alert_id in self._dirty_alerts
                if alert_id in self._alerts
            ]
            if alerts:
                self.store.save_alerts(alerts)
        if self._dirty_recommendations:
            recommendations = [
                self._recommendations[rec_id]
                for rec_id in self._dirty_recommendations
                if rec_id in self._recommendations
            ]
            if recommendations:
                self.store.save_recommendations(recommendations)
        self._dirty_alerts.clear()
        self._dirty_recommendations.clear()

    def _log(
        self, user_id: int | None, action: str, entity: str, details: dict[str, Any] | None = None
    ) -> None:
        if self.store is None:
            return
        logger = getattr(self.store, "log_action", None)
        if callable(logger):
            try:
                logger(user_id, action, entity, details or {})
            except Exception:  # noqa: BLE001 - le journal ne bloque pas l'action
                pass

    def update_thresholds(
        self, changes: dict[str, Any], *, user_id: int | None = None
    ) -> dict[str, Any]:
        """Applique et persiste les seuils globaux, puis recalcule."""
        current = asdict(self.thresholds)
        current.update({key: value for key, value in changes.items() if value is not None})
        new_thresholds = Thresholds.from_overrides(**current)
        self.thresholds = new_thresholds
        if self.store is not None:
            self.store.save_settings(asdict(new_thresholds), user_id)
        self.run(as_of=self._requested_as_of)
        self._log(user_id, "MODIFICATION_PARAMETRES_M4", "parametres", {"parametres": changes})
        return asdict(self.thresholds)

    def log_action(
        self,
        user_id: int | None,
        action: str,
        entity: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self._log(user_id, action, entity, details)

    # ------------------------------------------------------------------
    # Alertes
    # ------------------------------------------------------------------
    def _sync_alerts(self, analyses: list[ProductAnalysis], now: datetime) -> list[Alert]:
        generated: dict[str, Alert] = {}

        for analysis in analyses:
            candidate = build_alert(analysis, self.thresholds, now)
            if candidate is None:
                continue

            existing = self._alerts.get(candidate.id)
            if existing is not None:
                if existing.status is AlertStatus.RESOLUE:
                    candidate.created_at = existing.created_at
                    candidate.history = list(existing.history)
                    candidate.history.append(
                        {"at": now.isoformat(), "event": "REOUVERTURE", "level": candidate.level.value}
                    )
                    self._alerts[candidate.id] = candidate
                    self._dirty_alerts.add(candidate.id)
                elif _alert_signature(candidate) != _alert_signature(existing):
                    candidate.created_at = existing.created_at
                    candidate.status = existing.status
                    candidate.history = list(existing.history)
                    candidate.history.append(
                        {
                            "at": now.isoformat(),
                            "event": "MISE_A_JOUR",
                            "level": candidate.level.value,
                            "previous_level": existing.level.value,
                        }
                    )
                    self._alerts[candidate.id] = candidate
                    self._dirty_alerts.add(candidate.id)
                else:
                    generated[candidate.id] = existing
                    continue
            else:
                self._alerts[candidate.id] = candidate
                self._dirty_alerts.add(candidate.id)

            generated[candidate.id] = self._alerts[candidate.id]

        for alert in self._alerts.values():
            if alert.id in generated or alert.status is AlertStatus.RESOLUE:
                continue
            alert.status = AlertStatus.RESOLUE
            alert.resolved_at = now
            alert.updated_at = now
            alert.history.append({"at": now.isoformat(), "event": "RESOLUE_AUTOMATIQUEMENT"})
            self._dirty_alerts.add(alert.id)

        return sort_alerts(list(generated.values()))

    def list_alerts(
        self,
        *,
        level: AlertLevel | None = None,
        status: AlertStatus | None = None,
        alert_type: str | None = None,
        product_id: str | None = None,
        supplier_id: str | None = None,
        include_resolved: bool = False,
    ) -> list[Alert]:
        self._ensure_run()
        alerts = list(self._alerts.values())
        if not include_resolved:
            alerts = [a for a in alerts if a.status is not AlertStatus.RESOLUE]
        if level is not None:
            alerts = [a for a in alerts if a.level is level]
        if status is not None:
            alerts = [a for a in alerts if a.status is status]
        if alert_type is not None:
            alerts = [a for a in alerts if a.type.value == alert_type]
        if product_id is not None:
            alerts = [a for a in alerts if a.product_id == product_id]
        if supplier_id is not None:
            alerts = [a for a in alerts if a.supplier_id == supplier_id]
        return sort_alerts(alerts)

    def get_alert(self, alert_id: str) -> Alert:
        self._ensure_run()
        alert = self._alerts.get(alert_id)
        if alert is None:
            raise NotFoundError(f"Alerte inconnue : {alert_id}")
        return alert

    def set_alert_status(
        self,
        alert_id: str,
        status: AlertStatus,
        comment: str | None = None,
        *,
        user_id: int | None = None,
    ) -> Alert:
        alert = self.get_alert(alert_id)
        now = self._clock()

        if status is AlertStatus.RESOLUE:
            raise InvalidTransitionError(
                "Le statut RESOLUE est reserve a la resolution automatique par le moteur."
            )
        if alert.status is AlertStatus.RESOLUE and status is not AlertStatus.NOUVELLE:
            raise InvalidTransitionError("Cette alerte est resolue : seul NOUVELLE est autorise.")

        alert.status = status
        alert.updated_at = now
        if status is AlertStatus.NOUVELLE:
            alert.resolved_at = None
        event: dict[str, Any] = {
            "at": now.isoformat(),
            "event": "CHANGEMENT_STATUT",
            "status": status.value,
            "comment": comment,
        }
        if user_id is not None:
            event["user_id"] = user_id
        alert.history.append(event)
        if self.store is not None:
            self.store.save_alerts([alert])
        self._log(
            user_id,
            "CHANGEMENT_STATUT_ALERTE",
            "alerte",
            {"id": alert.id, "statut": status.value, "comment": comment},
        )
        return alert

    # ------------------------------------------------------------------
    # Recommandations
    # ------------------------------------------------------------------
    def _sync_recommendations(
        self, analyses: list[ProductAnalysis], now: datetime
    ) -> list[Recommendation]:
        products = self.repository.products_by_id()
        generated: dict[str, Recommendation] = {}

        for analysis in analyses:
            product = products[analysis.product_id]
            candidate = build_recommendation(
                analysis,
                product,
                self.repository.forecasts(analysis.product_id),
                self.thresholds,
                now,
            )
            if candidate is None:
                continue

            existing = self._recommendations.get(candidate.id)
            if existing is not None:
                # Une decision utilisateur est figee : elle ne doit pas etre
                # ecrasee par un recalcul automatique.
                if existing.status in {
                    RecommendationStatus.VALIDEE,
                    RecommendationStatus.MODIFIEE,
                    RecommendationStatus.REJETEE,
                }:
                    generated[existing.id] = existing
                    continue
                if (
                    existing.status is not RecommendationStatus.EXPIREE
                    and _recommendation_signature(candidate) == _recommendation_signature(existing)
                ):
                    generated[existing.id] = existing
                    continue
                candidate.created_at = existing.created_at
                candidate.history = list(existing.history)
                if existing.status is RecommendationStatus.EXPIREE:
                    candidate.history.append(
                        {"at": now.isoformat(), "event": "REOUVERTURE"}
                    )
                else:
                    candidate.history.append(
                        {
                            "at": now.isoformat(),
                            "event": "RECALCUL",
                            "previous_quantity": existing.recommended_quantity,
                            "new_quantity": candidate.recommended_quantity,
                        }
                    )
                self._recommendations[candidate.id] = candidate
                self._dirty_recommendations.add(candidate.id)
                generated[candidate.id] = candidate
                continue

            self._recommendations[candidate.id] = candidate
            self._dirty_recommendations.add(candidate.id)
            generated[candidate.id] = candidate

        for recommendation in self._recommendations.values():
            if (
                recommendation.id not in generated
                and recommendation.status is RecommendationStatus.PROPOSEE
            ):
                recommendation.status = RecommendationStatus.EXPIREE
                recommendation.updated_at = now
                recommendation.history.append(
                    {"at": now.isoformat(), "event": "EXPIREE_AUTOMATIQUEMENT"}
                )
                self._dirty_recommendations.add(recommendation.id)

        return list(generated.values())

    def list_recommendations(
        self,
        *,
        status: RecommendationStatus | None = None,
        supplier_id: str | None = None,
    ) -> list[Recommendation]:
        self._ensure_run()
        recommendations = list(self._recommendations.values())
        if status is not None:
            recommendations = [r for r in recommendations if r.status is status]
        if supplier_id is not None:
            recommendations = [r for r in recommendations if r.supplier_id == supplier_id]
        return sorted(
            recommendations,
            key=lambda r: (r.order_date, -r.estimated_cost, r.product_reference),
        )

    def get_recommendation(self, recommendation_id: str) -> Recommendation:
        self._ensure_run()
        recommendation = self._recommendations.get(recommendation_id)
        if recommendation is None:
            raise NotFoundError(f"Recommandation inconnue : {recommendation_id}")
        return recommendation

    def validate_recommendation(
        self,
        recommendation_id: str,
        *,
        quantity: float | None = None,
        order_date: date | None = None,
        comment: str | None = None,
        user_id: int | None = None,
    ) -> Recommendation:
        recommendation = self.get_recommendation(recommendation_id)
        if recommendation.status is RecommendationStatus.REJETEE:
            raise InvalidTransitionError("Cette proposition a ete rejetee : elle ne peut plus etre validee.")
        if recommendation.status is RecommendationStatus.EXPIREE:
            raise InvalidTransitionError("Cette proposition est expiree : relancez le calcul.")

        final_quantity = quantity if quantity is not None else recommendation.recommended_quantity
        if final_quantity <= 0:
            raise InvalidTransitionError("La quantite validee doit etre strictement positive.")
        final_date = order_date or recommendation.order_date
        changed = (
            abs(final_quantity - recommendation.recommended_quantity) > 1e-9
            or final_date != recommendation.order_date
        )

        now = self._clock()
        recommendation.status = (
            RecommendationStatus.MODIFIEE if changed else RecommendationStatus.VALIDEE
        )
        recommendation.validated_quantity = final_quantity
        recommendation.validated_order_date = final_date
        if user_id is not None:
            recommendation.validated_by = user_id
        recommendation.comment = comment
        recommendation.updated_at = now
        event: dict[str, Any] = {
            "at": now.isoformat(),
            "event": "VALIDATION",
            "status": recommendation.status.value,
            "quantity": final_quantity,
            "order_date": final_date.isoformat(),
            "comment": comment,
        }
        if user_id is not None:
            event["user_id"] = user_id
        recommendation.history.append(event)
        if self.store is not None:
            self.store.save_recommendations([recommendation])
        self._log(
            user_id,
            "VALIDATION_RECOMMANDATION",
            "recommandation",
            {
                "id": recommendation.id,
                "statut": recommendation.status.value,
                "quantite": final_quantity,
                "date_commande": final_date.isoformat(),
                "comment": comment,
            },
        )
        return recommendation

    def reject_recommendation(
        self,
        recommendation_id: str,
        motif: str | None = None,
        *,
        user_id: int | None = None,
    ) -> Recommendation:
        recommendation = self.get_recommendation(recommendation_id)
        if recommendation.status in {
            RecommendationStatus.VALIDEE,
            RecommendationStatus.MODIFIEE,
        }:
            raise InvalidTransitionError("Impossible de rejeter une proposition deja validee.")

        now = self._clock()
        recommendation.status = RecommendationStatus.REJETEE
        recommendation.comment = motif
        recommendation.updated_at = now
        if user_id is not None:
            recommendation.validated_by = user_id
        event: dict[str, Any] = {"at": now.isoformat(), "event": "REJET", "comment": motif}
        if user_id is not None:
            event["user_id"] = user_id
        recommendation.history.append(event)
        if self.store is not None:
            self.store.save_recommendations([recommendation])
        self._log(
            user_id,
            "REJET_RECOMMANDATION",
            "recommandation",
            {"id": recommendation.id, "motif": motif},
        )
        return recommendation

    def grouped_recommendations(self) -> list[SupplierOrderGroup]:
        self._ensure_run()
        active = [
            r
            for r in self._recommendations.values()
            if r.status
            in {
                RecommendationStatus.PROPOSEE,
                RecommendationStatus.VALIDEE,
                RecommendationStatus.MODIFIEE,
            }
        ]
        return group_by_supplier(active, self.repository.products_by_id())

    def export_recommendations_csv(
        self,
        *,
        supplier_id: str | None = None,
        include_decided: bool = True,
    ) -> str:
        recommendations = self.list_recommendations(supplier_id=supplier_id)
        if not include_decided:
            recommendations = [
                r for r in recommendations if r.status is RecommendationStatus.PROPOSEE
            ]
        return recommendations_to_csv(recommendations, self.repository.products_by_id())

    # ------------------------------------------------------------------
    # Analyses et KPI
    # ------------------------------------------------------------------
    def analyses(self, status: StockStatus | None = None) -> list[ProductAnalysis]:
        self._ensure_run()
        analyses = list(self._analyses.values())
        if status is not None:
            analyses = [a for a in analyses if a.status is status]
        return sorted(analyses, key=lambda a: (-a.priority_score, a.reference))

    def get_analysis(self, product_id: str) -> ProductAnalysis:
        self._ensure_run()
        analysis = self._analyses.get(product_id)
        if analysis is None:
            raise NotFoundError(f"Produit inconnu ou inactif : {product_id}")
        return analysis

    def kpis(self) -> Kpis:
        self._ensure_run()
        assert self._as_of is not None
        return self._compute_kpis(self._as_of)

    def _compute_kpis(self, as_of: date) -> Kpis:
        analyses = list(self._analyses.values())
        active_alerts = [
            a for a in self._alerts.values() if a.status is not AlertStatus.RESOLUE
        ]
        pending = [
            r
            for r in self._recommendations.values()
            if r.status is RecommendationStatus.PROPOSEE
        ]

        stock_value = round(sum(a.current_stock * a.unit_price for a in analyses), 2)
        annual_value = sum(a.annual_demand * a.unit_price for a in analyses)
        coverages = [a.coverage_days for a in analyses if a.coverage_days is not None]

        levels = Counter(a.level.value for a in active_alerts)
        types = Counter(a.type.value for a in active_alerts)

        top = sorted(analyses, key=lambda a: -a.priority_score)[:5]
        return Kpis(
            as_of=as_of,
            products_analyzed=len(analyses),
            stock_value=stock_value,
            stockout_rate=round(
                sum(1 for a in analyses if a.status is StockStatus.RUPTURE)
                / max(1, len(analyses)),
                4,
            ),
            average_coverage_days=round(sum(coverages) / len(coverages), 1) if coverages else None,
            rotation_rate=round(annual_value / stock_value, 2) if stock_value > 0 else None,
            active_alerts=len(active_alerts),
            alerts_by_level={level.value: levels.get(level.value, 0) for level in AlertLevel},
            alerts_by_type={t: types.get(t, 0) for t in ("RUPTURE", "RISQUE_RUPTURE", "SOUS_SEUIL", "SURSTOCK")},
            products_rupture=sum(1 for a in analyses if a.status is StockStatus.RUPTURE),
            products_risk=sum(1 for a in analyses if a.status is StockStatus.RISQUE_RUPTURE),
            products_overstock=sum(1 for a in analyses if a.status is StockStatus.SURSTOCK),
            pending_recommendations=len(pending),
            pending_order_value=round(sum(r.estimated_cost for r in pending), 2),
            top_priorities=[
                {
                    "product_id": a.product_id,
                    "reference": a.reference,
                    "designation": a.designation,
                    "status": a.status.value,
                    "level": a.level.value,
                    "priority_score": a.priority_score,
                    "stockout_date": a.stockout_date.isoformat() if a.stockout_date else None,
                }
                for a in top
                if a.status is not StockStatus.OK
            ],
        )

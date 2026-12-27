"""Interface en ligne de commande du module M4 (Stock Intelligence).

Par defaut, le CLI lit et ecrit dans PostgreSQL (``DATABASE_URL``), comme
l'API M4 : catalogue, mouvements, demande, previsions M3 et etat M4.

Exemples ::

    python -m inventory_intelligence.cli
    python -m inventory_intelligence.cli --limit 20
    python -m inventory_intelligence.cli --product 10002 --json
    python -m inventory_intelligence.cli --export-csv /tmp/commandes.csv

Pour un diagnostic hors base sur les fichiers M2 ::

    python -m inventory_intelligence.cli --dataset-m2 dataset --limit 20
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from inventory_intelligence.config import Thresholds
from inventory_intelligence.dataset_loader import DEMAND_SOURCES, load_m2_dataset
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.errors import StockIntelligenceError
from inventory_intelligence.formatting import fmt_date, fmt_days, fmt_money, fmt_number
from inventory_intelligence.repository import InMemoryRepository


def build_engine(thresholds: Thresholds | None = None) -> StockIntelligenceEngine:
    """Construit le moteur branche sur PostgreSQL (meme source que l'API M4)."""
    from inventory_intelligence.storage import PostgresRepository, PostgresStateStore

    import os

    repository = PostgresRepository(
        demand_source=os.getenv("M4_DEMAND_SOURCE", "auto").strip() or "auto"
    )
    store = PostgresStateStore()
    return StockIntelligenceEngine(repository, thresholds, store=store)


def print_report(
    engine: StockIntelligenceEngine,
    cfg: Thresholds,
    as_of: date,
    *,
    limit: int = 20,
) -> None:
    analyses = engine.analyses()
    alerts = engine.list_alerts()
    recommendations = engine.list_recommendations()
    kpis = engine.kpis()
    status_counts = Counter(analysis.status.value for analysis in analyses)

    print(f"\n=== Stock Intelligence (M4) - analyse du {fmt_date(as_of)} ===\n")
    print(
        f"Produits analyses : {len(analyses)} "
        f"({', '.join(f'{status} {count}' for status, count in sorted(status_counts.items()))})"
    )
    shown = analyses[:limit] if limit > 0 else analyses
    if limit > 0 and len(analyses) > limit:
        print(f"Top {len(shown)} par priorite (utiliser --limit 0 pour tout afficher) :")
    header = (
        f"{'Ref':<10} {'Produit':<32} {'Statut':<15} {'Stock':>8} {'ROP':>8} "
        f"{'Couv.':>8} {'Prio':>5}"
    )
    print(header)
    print("-" * len(header))
    for analysis in shown:
        print(
            f"{analysis.reference:<10} {analysis.designation[:32]:<32} "
            f"{analysis.status.value:<15} {fmt_number(analysis.current_stock):>8} "
            f"{fmt_number(analysis.reorder_point):>8} "
            f"{fmt_number(analysis.coverage_days, 1):>8} "
            f"{fmt_number(analysis.priority_score, 1):>5}"
        )

    print(
        f"\n-- Alertes actives ({len(alerts)}) : "
        f"CRITIQUE {kpis.alerts_by_level.get('CRITIQUE', 0)}, "
        f"AVERTISSEMENT {kpis.alerts_by_level.get('AVERTISSEMENT', 0)}, "
        f"INFORMATION {kpis.alerts_by_level.get('INFORMATION', 0)} --"
    )
    if not alerts:
        print("Aucune alerte.")
    shown_alerts = alerts[:limit] if limit > 0 else alerts
    if limit > 0 and len(alerts) > limit:
        print(f"Top {len(shown_alerts)} alertes par priorite :")
    for alert in shown_alerts:
        print(
            f"[{alert.level.value:<13}] {alert.priority_score:>5.1f} | {alert.message}\n"
            f"    Justification : {alert.justification}"
        )

    print(f"\n-- Recommandations ({len(recommendations)}) --")
    if not recommendations:
        print("Aucune recommandation.")
    shown_recommendations = recommendations[:limit] if limit > 0 else recommendations
    if limit > 0 and len(recommendations) > limit:
        print(f"Top {len(shown_recommendations)} recommandations :")
    for recommendation in shown_recommendations:
        print(
            f"{recommendation.urgency.value:<14} {recommendation.product_reference:<10} "
            f"{fmt_number(recommendation.recommended_quantity):>7} unite(s) "
            f"le {fmt_date(recommendation.order_date)} "
            f"({fmt_money(recommendation.estimated_cost, cfg.currency)}, "
            f"{recommendation.status.value})\n"
            f"    {recommendation.justification}"
        )

    print("\n-- KPI --")
    print(f"Valeur du stock          : {fmt_money(kpis.stock_value, cfg.currency)}")
    print(f"Taux de rupture          : {fmt_number(kpis.stockout_rate * 100, 1)} %")
    print(f"Couverture moyenne       : {fmt_days(kpis.average_coverage_days)}")
    print(f"Rotation annuelle        : {fmt_number(kpis.rotation_rate, 2)}")
    print(
        f"Alertes actives          : {kpis.active_alerts} "
        f"(critiques {kpis.alerts_by_level.get('CRITIQUE', 0)}, "
        f"avertissements {kpis.alerts_by_level.get('AVERTISSEMENT', 0)}, "
        f"informations {kpis.alerts_by_level.get('INFORMATION', 0)})"
    )
    print(f"Produits en rupture      : {kpis.products_rupture}")
    print(f"Produits a risque        : {kpis.products_risk}")
    print(f"Produits en surstock     : {kpis.products_overstock}")
    print(
        f"Commandes a passer       : {kpis.pending_recommendations} "
        f"({fmt_money(kpis.pending_order_value, cfg.currency)})"
    )
    print()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dashboard console du module Stock Intelligence.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Dossier CSV optionnel (diagnostic) au lieu de PostgreSQL.",
    )
    parser.add_argument(
        "--dataset-m2",
        type=Path,
        help="Repertoire du dataset reel M2 (contenant M2_donnees_stock/).",
    )
    parser.add_argument(
        "--forecasts",
        type=Path,
        help="CSV de previsions M3 (product_id,date,quantity,lower,upper,model).",
    )
    parser.add_argument(
        "--demand-source",
        choices=DEMAND_SOURCES,
        default="auto",
        help="Source de la demande en mode dataset M2 (defaut : auto).",
    )
    parser.add_argument(
        "--only-with-history",
        action="store_true",
        help="Ne garder que les produits ayant un historique de demande.",
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        help="Date d'analyse (defaut : dernier mouvement en base / dans le dataset).",
    )
    parser.add_argument("--product", help="Affiche l'analyse detaillee d'un produit.")
    parser.add_argument("--json", action="store_true", help="Sortie JSON complete.")
    parser.add_argument("--export-csv", type=Path, help="Exporte les recommandations en CSV.")
    parser.add_argument("--service-level", type=float, default=0.95)
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Nombre de lignes affichees par section (0 = tout afficher).",
    )
    args = parser.parse_args(argv)

    thresholds = Thresholds.from_overrides(service_level=args.service_level)
    if args.dataset_m2 is not None:
        repository, info = load_m2_dataset(
            args.dataset_m2,
            forecasts_file=args.forecasts,
            as_of=args.as_of,
            only_with_history=args.only_with_history,
            demand_source=args.demand_source,
        )
        as_of = info.as_of
        print(
            f"[dataset M2] source demande={info.demand_source} "
            f"(nettoyee {info.training_products}, brute {info.fallback_products}), "
            f"{info.products_total} produits "
            f"({info.products_with_history} avec historique, {info.products_dormant} sans historique), "
            f"{info.demand_movements_total} mouvements de demande, "
            f"{info.forecasts_total} previsions, "
            f"valeur stock {fmt_money(info.stock_value, thresholds.currency)}",
            file=sys.stderr,
        )
        for warning in info.warnings:
            print(f"[avertissement] {warning}", file=sys.stderr)
        engine = StockIntelligenceEngine(repository, thresholds)
        result = engine.run(as_of)
    elif args.data_dir is not None:
        repository = InMemoryRepository.from_directory(args.data_dir)
        engine = StockIntelligenceEngine(repository, thresholds)
        result = engine.run(args.as_of or date.today())
    else:
        engine = build_engine(thresholds)
        if args.as_of is not None:
            result = engine.run(args.as_of)
        else:
            result = engine.run()

    if args.json:
        if args.product:
            print(engine.get_analysis(args.product).model_dump_json(indent=2))
        else:
            print(result.model_dump_json(indent=2))
        return 0

    if args.product:
        try:
            analysis = engine.get_analysis(args.product)
        except StockIntelligenceError as exc:
            print(f"Erreur : {exc}", file=sys.stderr)
            return 1
        print(analysis.model_dump_json(indent=2))
        return 0

    if args.export_csv:
        args.export_csv.write_text(
            engine.export_recommendations_csv(), encoding="utf-8"
        )
        print(f"Export CSV ecrit dans {args.export_csv}")

    print_report(engine, thresholds, result.as_of, limit=args.limit)
    return 0


if __name__ == "__main__":
    sys.exit(main())

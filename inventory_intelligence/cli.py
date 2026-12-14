"""Interface en ligne de commande du module M4 (demonstration / verification).

Exemples ::

    python -m inventory_intelligence.cli
    python -m inventory_intelligence.cli --as-of 2026-12-14
    python -m inventory_intelligence.cli --product P-003 --json
    python -m inventory_intelligence.cli --export-csv /tmp/commandes.csv
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from inventory_intelligence.config import Thresholds
from inventory_intelligence.engine import StockIntelligenceEngine
from inventory_intelligence.formatting import fmt_date, fmt_days, fmt_money, fmt_number
from inventory_intelligence.repository import InMemoryRepository

DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "sample_data"


def build_engine(data_dir: Path | str | None = None, thresholds: Thresholds | None = None) -> StockIntelligenceEngine:
    repository = InMemoryRepository.from_directory(data_dir or DEFAULT_DATA_DIR)
    engine = StockIntelligenceEngine(repository, thresholds or Thresholds())
    engine.run()
    return engine


def print_report(engine: StockIntelligenceEngine, cfg: Thresholds, as_of: date) -> None:
    analyses = engine.analyses()
    alerts = engine.list_alerts()
    recommendations = engine.list_recommendations()
    kpis = engine.kpis()

    print(f"\n=== Stock Intelligence (M4) - analyse du {fmt_date(as_of)} ===\n")
    header = f"{'Ref':<10} {'Produit':<32} {'Statut':<15} {'Stock':>8} {'ROP':>8} {'Couv.':>8} {'Prio':>5}"
    print(header)
    print("-" * len(header))
    for analysis in analyses:
        print(
            f"{analysis.reference:<10} {analysis.designation[:32]:<32} "
            f"{analysis.status.value:<15} {fmt_number(analysis.current_stock):>8} "
            f"{fmt_number(analysis.reorder_point):>8} "
            f"{fmt_number(analysis.coverage_days, 1):>8} "
            f"{fmt_number(analysis.priority_score, 1):>5}"
        )

    print("\n-- Alertes actives --")
    if not alerts:
        print("Aucune alerte.")
    for alert in alerts:
        print(
            f"[{alert.level.value:<13}] {alert.priority_score:>5.1f} | {alert.message}\n"
            f"    Justification : {alert.justification}"
        )

    print("\n-- Recommandations --")
    if not recommendations:
        print("Aucune recommandation.")
    for recommendation in recommendations:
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
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--product", help="Affiche l'analyse detaillee d'un produit.")
    parser.add_argument("--json", action="store_true", help="Sortie JSON complete.")
    parser.add_argument("--export-csv", type=Path, help="Exporte les recommandations en CSV.")
    parser.add_argument("--service-level", type=float, default=0.95)
    args = parser.parse_args(argv)

    thresholds = Thresholds.from_overrides(service_level=args.service_level)
    repository = InMemoryRepository.from_directory(args.data_dir)
    engine = StockIntelligenceEngine(repository, thresholds)
    result = engine.run(args.as_of)

    if args.json:
        if args.product:
            print(engine.get_analysis(args.product).model_dump_json(indent=2))
        else:
            print(result.model_dump_json(indent=2))
        return 0

    if args.product:
        analysis = engine.get_analysis(args.product)
        print(analysis.model_dump_json(indent=2))
        return 0

    if args.export_csv:
        args.export_csv.write_text(
            engine.export_recommendations_csv(), encoding="utf-8"
        )
        print(f"Export CSV ecrit dans {args.export_csv}")

    print_report(engine, thresholds, args.as_of)
    return 0


if __name__ == "__main__":
    sys.exit(main())

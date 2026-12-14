"""Configuration centrale du module Stock Intelligence (M4).

Toutes les valeurs de seuils sont parametrables : elles peuvent etre
surchargees par produit (``Product.service_level``, ``Product.max_stock``...)
ou globalement via ``Thresholds``.  Aucun seuil n'est code en dur dans les
algorithmes.

Correspondance avec le cahier des charges (F12, F26) : les seuils
``max_coverage_days``, ``low_rotation_threshold`` et ``near_reorder_factor``
sont ceux que l'interface (Streamlit) doit exposer comme "seuils d'alerte".
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from statistics import NormalDist


def z_score(service_level: float) -> float:
    """Quantile de la loi normale centree reduite associe a un niveau de service.

    Exemple : 0.95 -> 1.645, 0.99 -> 2.326.
    """
    if not 0.5 <= service_level < 1.0:
        raise ValueError("Le niveau de service doit etre dans l'intervalle [0.5, 1.0[.")
    return round(NormalDist().inv_cdf(service_level), 4)


@dataclass(frozen=True)
class Thresholds:
    """Parametres globaux du moteur de decision."""

    # --- Niveau de service / stock de securite ---------------------------
    service_level: float = 0.95
    """Niveau de service cible utilise si le produit n'en definit pas."""

    # --- Historique de la demande ---------------------------------------
    history_window_days: int = 90
    """Fenetre d'historique utilisee pour estimer moyenne et ecart-type."""

    min_history_days: int = 21
    """Nombre minimal de jours d'historique pour considerer l'estimation fiable."""

    # --- Horizon de prevision / cycle de revue --------------------------
    review_period_days: int = 7
    """Periode de revue : on couvre le delai de livraison + cette periode."""

    default_horizon_days: int = 30
    """Horizon minimal de projection pour la detection des risques."""

    # --- Seuils metier ---------------------------------------------------
    max_coverage_days: float = 60.0
    """Au-dela de cette couverture (stock / demande moyenne), surstock."""

    low_rotation_threshold: float = 4.0
    """Rotation annuelle minimale acceptable (en nombre de fois)."""

    near_reorder_factor: float = 1.4
    """Bande d'information entre le point de commande et ROP * ce facteur."""

    # --- Parametres par defaut pour les produits -------------------------
    default_ordering_cost: float = 60.0
    """Cout fixe d'une commande (utilise dans l'EOQ)."""

    default_holding_rate: float = 0.20
    """Cout annuel de detention exprime en fraction du prix unitaire."""

    default_lead_time_std_ratio: float = 0.10
    """Incertitude relative sur le delai fournisseur (sigma_LT = ratio * LT)."""

    default_min_order_qty: float = 1.0
    default_pack_size: int = 1

    # --- Divers -----------------------------------------------------------
    currency: str = "MAD"
    priority_value_scale: float = 10_000.0
    """Echelle monetaire utilisee pour normaliser l'impact financier."""

    @classmethod
    def from_overrides(cls, **overrides: object) -> "Thresholds":
        """Construit des seuils en surchargeant uniquement les champs connus."""
        known = {f.name for f in fields(cls)}
        unknown = set(overrides) - known
        if unknown:
            raise ValueError(f"Seuils inconnus : {sorted(unknown)}")
        return cls(**overrides)  # type: ignore[arg-type]

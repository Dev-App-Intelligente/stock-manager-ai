-- =====================================================================
-- Projet 09 - Assistant intelligent de gestion des stocks
-- Script de création de la base PostgreSQL (module M1)
-- Convention : noms en snake_case, sans accents.
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- 1. Référentiel : utilisateurs, fournisseurs, catégories
-- ---------------------------------------------------------------------

CREATE TABLE utilisateurs (
    id                 SERIAL PRIMARY KEY,
    nom                VARCHAR(100) NOT NULL,
    email              VARCHAR(150) NOT NULL UNIQUE,
    mot_de_passe_hache VARCHAR(255) NOT NULL,             -- bcrypt / argon2, jamais en clair
    role               VARCHAR(30)  NOT NULL
                       CHECK (role IN ('admin', 'gestionnaire_stock', 'responsable_achats', 'direction')),
    actif              BOOLEAN      NOT NULL DEFAULT TRUE,
    date_creation      TIMESTAMP    NOT NULL DEFAULT NOW()
);

CREATE TABLE fournisseurs (
    id            SERIAL PRIMARY KEY,
    nom           VARCHAR(150) NOT NULL UNIQUE,
    contact       VARCHAR(150),
    email         VARCHAR(150),
    telephone     VARCHAR(30),
    delai_moyen   INTEGER NOT NULL DEFAULT 7 CHECK (delai_moyen >= 0),   -- en jours
    actif         BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE categories (
    id           SERIAL PRIMARY KEY,
    nom          VARCHAR(100) NOT NULL UNIQUE,
    description  TEXT
);

-- ---------------------------------------------------------------------
-- 2. Produits (F1, F12)
-- ---------------------------------------------------------------------

CREATE TABLE produits (
    id               SERIAL PRIMARY KEY,
    reference        VARCHAR(50)  NOT NULL UNIQUE,
    designation      VARCHAR(200) NOT NULL,
    id_categorie     INTEGER REFERENCES categories(id)   ON DELETE SET NULL,
    id_fournisseur   INTEGER REFERENCES fournisseurs(id) ON DELETE SET NULL,
    prix_unitaire    NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (prix_unitaire >= 0),
    unite            VARCHAR(20)  NOT NULL DEFAULT 'unite',
    delai_livraison  INTEGER      NOT NULL DEFAULT 7 CHECK (delai_livraison >= 0),  -- en jours
    stock_actuel     NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (stock_actuel >= 0),  -- mis à jour par trigger
    stock_securite   NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (stock_securite >= 0),
    point_commande   NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (point_commande >= 0),
    stock_max        NUMERIC(12,2) CHECK (stock_max IS NULL OR stock_max >= 0),
    seuils_manuels   BOOLEAN      NOT NULL DEFAULT FALSE,  -- TRUE = seuils saisis à la main, M4 ne les écrase pas
    archive          BOOLEAN      NOT NULL DEFAULT FALSE,  -- archivage au lieu de suppression
    date_creation    TIMESTAMP    NOT NULL DEFAULT NOW(),
    date_modification TIMESTAMP   NOT NULL DEFAULT NOW(),
    CHECK (stock_max IS NULL OR stock_max >= point_commande)
);

-- ---------------------------------------------------------------------
-- 2b. Demande journalière nettoyée M2 (source M4/M3)
-- ---------------------------------------------------------------------

CREATE TABLE produits_demande_nettoyee (
    id_produit INTEGER PRIMARY KEY REFERENCES produits(id) ON DELETE CASCADE
);

CREATE TABLE demandes_journalieres (
    id_produit   INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
    date_demande DATE NOT NULL,
    quantite     NUMERIC(12,2) NOT NULL CHECK (quantite > 0),
    PRIMARY KEY (id_produit, date_demande)
);

-- ---------------------------------------------------------------------
-- 3. Mouvements de stock (F2, F3, F5)
--    entree / sortie / retour : quantite > 0
--    ajustement : quantite signée (+ ou -), écart d'inventaire
-- ---------------------------------------------------------------------

CREATE TABLE mouvements (
    id              SERIAL PRIMARY KEY,
    id_produit      INTEGER NOT NULL REFERENCES produits(id) ON DELETE RESTRICT,
    type            VARCHAR(20) NOT NULL
                    CHECK (type IN ('entree', 'sortie', 'retour', 'ajustement')),
    quantite        NUMERIC(12,2) NOT NULL,
    date_mouvement  TIMESTAMP NOT NULL DEFAULT NOW(),
    commentaire     TEXT,
    id_utilisateur  INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
    CHECK (
        (type IN ('entree', 'sortie', 'retour') AND quantite > 0)
        OR (type = 'ajustement' AND quantite <> 0)
    )
);

-- ---------------------------------------------------------------------
-- 4. Prévisions et évaluation des modèles (F7 à F9, module M3)
-- ---------------------------------------------------------------------

CREATE TABLE previsions (
    id               SERIAL PRIMARY KEY,
    id_produit       INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
    date_prevue      DATE NOT NULL,
    quantite_prevue  NUMERIC(12,2) NOT NULL CHECK (quantite_prevue >= 0),
    borne_inf        NUMERIC(12,2),
    borne_sup        NUMERIC(12,2),
    modele           VARCHAR(50) NOT NULL,
    date_calcul      TIMESTAMP NOT NULL DEFAULT NOW(),
    CHECK (borne_inf IS NULL OR borne_sup IS NULL OR borne_inf <= borne_sup),
    UNIQUE (id_produit, date_prevue, date_calcul)
);

CREATE TABLE evaluations_modeles (
    id            SERIAL PRIMARY KEY,
    id_produit    INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
    modele        VARCHAR(50) NOT NULL,
    mae           NUMERIC(12,4),
    rmse          NUMERIC(12,4),
    wape          NUMERIC(14,4),
    mape          NUMERIC(14,4),
    selectionne   BOOLEAN NOT NULL DEFAULT FALSE,   -- meilleur modèle retenu pour ce produit
    date_calcul   TIMESTAMP NOT NULL DEFAULT NOW()
);

-- ---------------------------------------------------------------------
-- 5. Alertes et recommandations (F13 à F21, module M4)
-- ---------------------------------------------------------------------

CREATE TABLE alertes (
    id               SERIAL PRIMARY KEY,
    id_externe       VARCHAR(64) NOT NULL UNIQUE,
    id_produit       INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
    type             VARCHAR(30) NOT NULL
                     CHECK (type IN ('rupture', 'risque_rupture', 'sous_seuil', 'surstock')),
    niveau           VARCHAR(20) NOT NULL
                     CHECK (niveau IN ('information', 'avertissement', 'critique')),
    message          TEXT NOT NULL,
    justification    TEXT,                       -- explicabilité (M4.9)
    priorite         NUMERIC(5,1) NOT NULL DEFAULT 0,
    metrics          JSONB,
    donnees          JSONB,                      -- état complet M4 (historique, métriques...)
    date_alerte      TIMESTAMP NOT NULL DEFAULT NOW(),
    date_mise_a_jour TIMESTAMP NOT NULL DEFAULT NOW(),
    date_resolution  TIMESTAMP,
    statut           VARCHAR(20) NOT NULL DEFAULT 'nouvelle'
                     CHECK (statut IN ('nouvelle', 'vue', 'traitee', 'ignoree', 'resolue'))
);

CREATE TABLE recommandations (
    id                SERIAL PRIMARY KEY,
    id_externe        VARCHAR(64) NOT NULL UNIQUE,
    id_produit        INTEGER NOT NULL REFERENCES produits(id) ON DELETE CASCADE,
    id_fournisseur    INTEGER REFERENCES fournisseurs(id) ON DELETE SET NULL,  -- regroupement F19
    quantite          NUMERIC(12,2) NOT NULL CHECK (quantite > 0),
    quantite_validee  NUMERIC(12,2) CHECK (quantite_validee IS NULL OR quantite_validee > 0),  -- si modifiée (F20)
    date_commande     DATE NOT NULL,
    priorite          SMALLINT NOT NULL DEFAULT 3 CHECK (priorite BETWEEN 1 AND 5),  -- 1 = plus urgent
    urgence           VARCHAR(20),
    methode           VARCHAR(30),               -- 'eoq', 'demande_delai_ss', ...
    justification     TEXT,
    statut            VARCHAR(20) NOT NULL DEFAULT 'proposee'
                      CHECK (statut IN ('proposee', 'validee', 'modifiee', 'rejetee', 'commandee', 'expiree')),
    id_valideur       INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
    date_creation     TIMESTAMP NOT NULL DEFAULT NOW(),
    date_decision     TIMESTAMP,
    date_mise_a_jour TIMESTAMP NOT NULL DEFAULT NOW(),
    donnees           JSONB
);

CREATE TABLE parametres_m4 (
    id              INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    seuils          JSONB NOT NULL,
    date_modification TIMESTAMP NOT NULL DEFAULT NOW(),
    id_utilisateur  INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- 6. Traçabilité (F28)
-- ---------------------------------------------------------------------

CREATE TABLE journal_actions (
    id              BIGSERIAL PRIMARY KEY,
    id_utilisateur  INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
    action          VARCHAR(50)  NOT NULL,       -- 'creation', 'modification', 'validation', 'connexion'...
    entite          VARCHAR(50)  NOT NULL,       -- 'produit', 'recommandation'...
    id_entite       INTEGER,
    details         JSONB,
    date_action     TIMESTAMP NOT NULL DEFAULT NOW()
);

-- ---------------------------------------------------------------------
-- 7. Index (filtres F3, F25 et performance du dashboard)
-- ---------------------------------------------------------------------

CREATE INDEX idx_demandes_produit_date  ON demandes_journalieres(id_produit, date_demande);
CREATE INDEX idx_mouvements_date        ON mouvements(date_mouvement);
CREATE INDEX idx_produits_categorie     ON produits(id_categorie);
CREATE INDEX idx_produits_fournisseur   ON produits(id_fournisseur);
CREATE INDEX idx_mouvements_produit_date ON mouvements(id_produit, date_mouvement);
CREATE INDEX idx_mouvements_type        ON mouvements(type);
CREATE INDEX idx_previsions_produit_date ON previsions(id_produit, date_prevue);
CREATE INDEX idx_alertes_statut_niveau  ON alertes(statut, niveau);
CREATE INDEX idx_recommandations_statut ON recommandations(statut, id_fournisseur);
CREATE INDEX idx_journal_date           ON journal_actions(date_action);

-- ---------------------------------------------------------------------
-- 8. Triggers
-- ---------------------------------------------------------------------

-- 8.1 Calcul automatique du stock à chaque mouvement (F5)
--     Un stock négatif est refusé grâce au CHECK sur produits.stock_actuel.
CREATE OR REPLACE FUNCTION maj_stock_apres_mouvement()
RETURNS TRIGGER AS $$
DECLARE
    delta NUMERIC(12,2);
BEGIN
    delta := CASE NEW.type
                 WHEN 'entree'     THEN  NEW.quantite
                 WHEN 'retour'     THEN  NEW.quantite
                 WHEN 'sortie'     THEN -NEW.quantite
                 WHEN 'ajustement' THEN  NEW.quantite
             END;

    UPDATE produits
       SET stock_actuel = stock_actuel + delta,
           date_modification = NOW()
     WHERE id = NEW.id_produit;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_maj_stock
AFTER INSERT ON mouvements
FOR EACH ROW EXECUTE FUNCTION maj_stock_apres_mouvement();

-- 8.2 Les mouvements sont immuables : une erreur se corrige par un ajustement.
CREATE OR REPLACE FUNCTION interdire_modif_mouvement()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Les mouvements ne peuvent pas être modifiés ou supprimés : utilisez un ajustement.';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_mouvements_immuables
BEFORE UPDATE OR DELETE ON mouvements
FOR EACH ROW EXECUTE FUNCTION interdire_modif_mouvement();

-- 8.3 Date de modification des produits
CREATE OR REPLACE FUNCTION maj_date_modification()
RETURNS TRIGGER AS $$
BEGIN
    NEW.date_modification := NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_produits_date_modif
BEFORE UPDATE ON produits
FOR EACH ROW EXECUTE FUNCTION maj_date_modification();

-- ---------------------------------------------------------------------
-- 9. Vue utile pour le dashboard (F22, F24)
-- ---------------------------------------------------------------------

CREATE VIEW v_etat_stock AS
SELECT p.id,
       p.reference,
       p.designation,
       c.nom  AS categorie,
       f.nom  AS fournisseur,
       p.stock_actuel,
       p.stock_securite,
       p.point_commande,
       p.stock_max,
       p.stock_actuel * p.prix_unitaire AS valeur_stock,
       CASE
           WHEN p.stock_actuel = 0                     THEN 'rupture'
           WHEN p.stock_actuel <= p.stock_securite     THEN 'critique'
           WHEN p.stock_actuel <= p.point_commande     THEN 'a_commander'
           WHEN p.stock_max IS NOT NULL
                AND p.stock_actuel > p.stock_max       THEN 'surstock'
           ELSE 'normal'
       END AS etat
FROM produits p
LEFT JOIN categories   c ON c.id = p.id_categorie
LEFT JOIN fournisseurs f ON f.id = p.id_fournisseur
WHERE p.archive = FALSE;

COMMIT;

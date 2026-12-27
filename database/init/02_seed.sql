-- =====================================================================
-- Jeu de données de test (petit volume, pour développer et tester)
-- Les vraies données historiques seront importées par le pipeline M2.
-- =====================================================================

BEGIN;

-- Mot de passe de test : "admin123" (hash bcrypt) - à changer en production
INSERT INTO utilisateurs (nom, email, mot_de_passe_hache, role) VALUES
('Administrateur', 'admin@stock.local',        '$2b$12$aBeq5Qm5Cw4h.cMbqldzXu1WD5h5zslkpadz2wC.OtevC3qmxG6oa', 'admin'),
('Gestionnaire',   'gestionnaire@stock.local', '$2b$12$aBeq5Qm5Cw4h.cMbqldzXu1WD5h5zslkpadz2wC.OtevC3qmxG6oa', 'gestionnaire_stock'),
('Acheteur',       'achats@stock.local',       '$2b$12$aBeq5Qm5Cw4h.cMbqldzXu1WD5h5zslkpadz2wC.OtevC3qmxG6oa', 'responsable_achats'),
('Directeur',      'direction@stock.local',    '$2b$12$aBeq5Qm5Cw4h.cMbqldzXu1WD5h5zslkpadz2wC.OtevC3qmxG6oa', 'direction');

INSERT INTO fournisseurs (nom, contact, email, delai_moyen) VALUES
('Atlas Distribution', 'M. Benali',  'contact@atlas.test',  5),
('Maghreb Fournitures', 'Mme Idrissi', 'ventes@maghreb.test', 10),
('Sud Import',          'M. Tazi',     'info@sudimport.test', 15);

INSERT INTO categories (nom, description) VALUES
('Alimentaire',  'Produits alimentaires secs'),
('Boissons',     'Eaux, jus et sodas'),
('Hygiène',      'Produits d''hygiène et d''entretien');

INSERT INTO produits (reference, designation, id_categorie, id_fournisseur, prix_unitaire, unite,
                      delai_livraison, stock_securite, point_commande, stock_max) VALUES
('ALI-001', 'Riz 1 kg',             1, 1, 12.50, 'sac',     5,  40, 100, 400),
('ALI-002', 'Huile 1 L',            1, 2, 18.00, 'bouteille', 10, 30,  80, 300),
('BOI-001', 'Eau minérale 1,5 L',   2, 1,  5.00, 'bouteille', 5,  100, 250, 1000),
('BOI-002', 'Jus d''orange 1 L',    2, 3, 14.00, 'brique',  15, 20,  60, 200),
('HYG-001', 'Savon liquide 500 ml', 3, 2, 22.00, 'flacon',  10, 15,  40, 150);

-- Mouvements : le trigger met à jour stock_actuel automatiquement
INSERT INTO mouvements (id_produit, type, quantite, date_mouvement, commentaire, id_utilisateur) VALUES
(1, 'entree',     300, NOW() - INTERVAL '20 days', 'Stock initial', 2),
(2, 'entree',     150, NOW() - INTERVAL '20 days', 'Stock initial', 2),
(3, 'entree',     800, NOW() - INTERVAL '20 days', 'Stock initial', 2),
(4, 'entree',     500, NOW() - INTERVAL '20 days', 'Stock initial', 2),
(5, 'entree',      60, NOW() - INTERVAL '20 days', 'Stock initial', 2),
(1, 'sortie',     120, NOW() - INTERVAL '10 days', 'Ventes', 2),
(2, 'sortie',      90, NOW() - INTERVAL '8 days',  'Ventes', 2),
(3, 'sortie',     500, NOW() - INTERVAL '5 days',  'Ventes', 2),
(3, 'retour',      10, NOW() - INTERVAL '4 days',  'Retour client', 2),
(5, 'sortie',      55, NOW() - INTERVAL '3 days',  'Ventes', 2),
(1, 'ajustement',  -4, NOW() - INTERVAL '1 day',   'Écart inventaire', 2);

COMMIT;

-- Dossier multi-pièces (extension A5) : catégories de pièces COMPLÉMENTAIRES nécessaires en plus de la catégorie principale.
-- Elles ne servent qu'à la planification des achats : la correspondance automatique (A3) et la réservation restent limitées à la pièce principale.
ALTER TABLE repair_requests
    ADD COLUMN additional_categories TEXT[] NOT NULL DEFAULT '{}',
    ADD CONSTRAINT repair_additional_categories_valid CHECK (
        additional_categories <@ ARRAY['PUMP','ELECTRONIC_BOARD','MOTOR','SENSOR','ACCESSORY']::TEXT[]
        AND cardinality(additional_categories) <= 3
        AND (cardinality(additional_categories) = 0 OR category IS NOT NULL)          -- des pièces complémentaires exigent une catégorie principale
        AND (category IS NULL OR NOT (category = ANY (additional_categories)))        -- jamais la catégorie principale en double
    );

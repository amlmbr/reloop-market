-- Réceptions : compteur de tentatives par ligne. Un rejeu après issue inconnue (délai dépassé) commence TOUJOURS par vérifier l'état côté service Stock avant de réécrire.
ALTER TABLE receipt_lines ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0);
ALTER TABLE receipt_lines ADD COLUMN last_attempt_at TIMESTAMPTZ;

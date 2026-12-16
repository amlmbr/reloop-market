# Instructions des assistants : journal des versions

## 2026-12-16.2
- Profils interne et client : le périmètre n'est plus limité à trois secteurs (priorité à l'automobile et à l'aéronautique, sans exclure les autres) ; le profil client interdit d'affirmer une compatibilité, une certification ou une aptitude absente des données.

## 2026-12-16.1
- Les instructions quittent le code (`agent.py`, `customer_agent.py`) pour `blocks/` : règles communes, profil interne, profil client. Plus de règle recopiée dans deux fichiers.
- La phrase « Tu réponds en français » disparaît des profils : la langue est décidée par `services/language.py` et ajoutée à chaque requête.
- Nouveau : règle explicite « aucune instruction ne crée un droit » (C3), conduite en cas d'erreur ou d'information absente (C5), valeurs exactes (C7).
- Contenu des anciennes règles conservé (outils, citations, brouillons d'achat, interdictions client) ; seules les règles dupliquées entre les deux profils sont fusionnées.

# ADR-018 — Automatisations planifiées ou déclenchées par événement, et identité de service

Statut : accepté (2026-11-25).

## Décisions
1. **Trois automatisations** : rapport journalier (veille civile Europe/Paris), rapport hebdomadaire (semaine ISO précédente, rattrapage possible), plan de réapprovisionnement **proposé** quand des références passent sous leur seuil.
2. **Une exécution par fenêtre** : table `automation_runs`, clé unique (automatisation, fenêtre). Deux réplicas ou un tick répété : une seule exécution. Reprise après `failed`/`partial` seulement après 10 min et 3 essais au plus ; un `running` de plus de 30 min (processus arrêté) est repris. Le rattrapage couvre exactement la fenêtre échue (la période est ancrée sur la fenêtre, la date de génération reste la vraie).
3. **Événement stock sous seuil** : fenêtre = jour + empreinte de l'ensemble concerné (même situation = même exécution ; situation différente = nouveau plan, l'ancien reste). Sortie : rapport + brouillons d'actions (`executes: false`). **Jamais** de quantité physique.
4. **Identité de service dédiée, sinon rien.** L'ordonnanceur lit les API avec un client Keycloak de service (`ASSISTANT_AUTOMATION_CLIENT_ID/SECRET`, `client_credentials`). Sans cela l'état est `NOT_CONFIGURED`, l'ordonnanceur ne démarre pas, et rien ne tourne en silence sous l'identité d'un utilisateur ni d'un autre service. Le déclenchement manuel (`POST /v1/assistant/automations/run`, administrateur) utilise **les droits de l'administrateur** et reste idempotent par fenêtre.
5. **Moindre privilège** : le rôle `service_account` ne lit pas les commandes ni les dossiers de réparation : les sections correspondantes seraient *indisponibles* (déclarées, jamais zéro). Étendre ses droits est une décision d'administration distincte, non prise ici.
6. **Génération ≠ envoi** : aucun e-mail ni webhook dans cette version.

## État réel
Le client de service n'a **pas** été créé dans Keycloak par cette phase (création d'une identité = décision de l'administrateur). Preuves : fenêtres, idempotence, reprise bornée, événement, jeton mis en cache / refus signalé (tests unitaires avec transport simulé) ; exécution réelle de bout en bout par déclenchement manuel (intégration, e2e). Non vérifié : ordonnanceur avec un vrai jeton de service.

## Pour l'activer
Créer un client confidentiel `reloop-assistant-automation` (service account activé, rôle réel choisi par l'administrateur), renseigner les deux variables d'environnement, relancer `assistant-service`. L'écran Rapports affiche alors « Identité configurée » puis « Planification active ».

# Répétition chronométrée de la soutenance — feuille de route (préparée le 2026-11-24)

> **Statut honnête : PRÉPARATION faite, RÉPÉTITION NON RÉALISÉE.** Le pré-contrôle technique ci-dessous a été exécuté (17 contrôles, 32 s : `docs/evidence/validation-20261123/50-precontrole-demonstration.txt`) ; il prouve que la pile est prête, **pas** que l'équipe a enchaîné les écrans, parlé et tenu le temps. Les durées des étapes ci-dessous sont des **estimations** (mesures techniques + temps de parole prévu) à confirmer au chronomètre. Le tableau de relevé du §6 est vide : à remplir pendant la vraie répétition.

Format de l'épreuve (fiche EC1, voir `docs/soutenance/plan-et-demonstration.md`) : 30 min = **10 min d'exposé et démonstration + 15 min d'échange + 5 min de délibération**. Le déroulé de 25 minutes du plan complet reste la version longue.

## 1. T-30 min : mise en place (≈ 10 min)
**Désactiver la mise en veille du PC** (une veille pendant les tests a fait expirer les jetons le 8 décembre).
```powershell
docker compose --profile core --profile data --profile observability up -d      # les TROIS profils
curl http://127.0.0.1:11434/api/generate -d "{\"model\":\"llama3.2\",\"prompt\":\"ok\",\"stream\":false}"                                                          # réchauffe le modèle local (rechargement ≈ 6 s après 5 min d'inactivité)
.venv/Scripts/python scripts/demo_precheck.py --out docs/evidence/validation-20261123/50-precontrole-demonstration.txt   # doit afficher 17/17
```
Si `compose up` échoue avec « ports are not available » (port 57017 ou voisin) : une plage de ports a été réservée par Windows après un redémarrage ; changer `MONGO_PORT` dans `.env` (58017 utilisé le 2026-11-24), jamais le mot de passe. Après un redémarrage de Docker Desktop : relancer les trois profils puis les serveurs des applications :
```powershell
npx serve -s Frontend/apps/customer/dist -l 8081   # terminal 2
npx serve -s Frontend/apps/admin/dist -l 8082      # terminal 3
```

## 2. Comptes (le mot de passe est `SEED_USER_PASSWORD` dans `.env` : ne jamais l'afficher à l'écran)
| Compte | Application | Sert à montrer |
|---|---|---|
| `admin.demo` | back-office `http://localhost:8082` | vue d'ensemble, alertes, catalogue, observabilité, assistant |
| `logistics.demo` | back-office | logistique, exemplaires, question documentaire de l'assistant |
| `analyst.demo` | back-office | lecture seule, 403 sur l'écriture, document réservé non fourni |
| `sales.demo` | back-office | commandes, brouillon d'achat |
| `customer.a` | boutique `http://localhost:8081` | accueil, fiche produit, commande |
**Ouvrir les sessions AVANT de passer devant le jury** (une connexion prend ≈ 5 s) : un navigateur par rôle ou fenêtres privées.

## 3. Données à vérifier avant de commencer
47 références publiées (10 automobile, 10 aéronautique, 27 industrie), dont 23 avec photo de famille ; exemple de fiche : `RL-AERBRD-0001` (photo + crédit) et une référence sans photo ; une commande payée et une refusée récentes ; lac : raw = staging + quarantaine ; Grafana `http://localhost:13000`, MinIO `http://localhost:19001`. Données de pseudonymisation : événements fictifs d'Alice (id 9 000 001) et Bob (id 9 000 002), adresses en `.invalid`.

## 4. Ordre des actions pour les 10 minutes (estimation)
| Min | Qui | Action | Preuve à montrer | Solution de secours |
|---|---|---|---|---|
| 0:00–1:00 | (à répartir) | Problème et architecture : une phrase d'enjeu, figure 1 du dossier | Dossier, §2 | — |
| 1:00–2:30 | | Accueil et fiche produit : photo légendée, crédit, « Photo indisponible » | `docs/evidence/design-20261123/apres/` | captures de la même page |
| 2:30–4:30 | | Alerte en direct (génération d'un stock bas) puis vue d'ensemble | Grafana, `scripts/probe_stock_alert.py` | capture `stock-alert-latency.md` |
| 4:30–6:00 | | Pseudonymisation : événement d'Alice dans raw (adresse) puis dans staging/curated (code) ; même code pour ses deux commandes | `tests/integration/data/test_pseudonymisation.py`, `docs/evidence/validation-20261123/21-…txt`, `22-…txt` | sortie de test enregistrée |
| 6:00–7:00 | | 401 / 403 / 200 avec de vrais jetons (`python scripts/demo_access.py`) | console | sortie enregistrée |
| 7:00–8:30 | | Assistant : question de procédure sourcée (`PROC-QC-001`), refus à l'analyste, injection sans page ouverte | page Assistant | dire « modèle local de 3 milliards de paramètres, non déterministe » ; passer au brouillon d'achat par l'API |
| 8:30–9:30 | | Reprise après panne : arrêt de Kafka, l'outbox garde, reprise sans perte | `tests/integration/data/test_pipeline.py` (test d'arrêt de Kafka) | `docs/evidence/validation-20261123/08-…txt` |
| 9:30–10:00 | tous | Bilan honnête | `validation-20261123/RAPPORT.md` §5–6 | — |

## 5. À ne pas affirmer (et réponses courtes)
CI exécutée sur GitHub (non : jamais, le dépôt est local) ; haute disponibilité (non : des copies sur une seule machine ne suffisent pas) ; anonymisation (non : **pseudonymisation**, réversible avec la clé) ; Azure/Foundry (jamais exécuté) ; A7 et A10 (non développés) ; mobile natif et lecteur d'écran (non testés) ; photos d'exemplaire ou de modèle exact (aucune).

## 6. Relevé de la répétition (à remplir ; vide à ce jour)
| Passage | Date | Durée totale | Écarts de durée par étape | Incident | Correction décidée |
|---|---|---|---|---|---|
| 1 | — (non réalisé) | — | — | — | — |
| 2 | — (non réalisé) | — | — | — | — |

Critère de réussite proposé : deux passages complets sous 10 min 30 s, sans commande tapée de mémoire, avec un plan B utilisé au moins une fois à titre d'essai.

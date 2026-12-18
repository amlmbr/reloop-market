# event-generator : générateur d'événements de test

**Rôle** : publie dans Kafka des événements **synthétiques** (marqués `synthetic`, exclus des rapports) pour démontrer la charge, les pannes et les alertes. Jamais d'événement de production.

```bash
python Backend/data/event-generator/generate.py --bootstrap 127.0.0.1:19092 --scenario chaos --orders 40 --seed 7
```

| Scénario | Effet |
|---|---|
| `normal` | flux régulier de commandes, paiements et mouvements de stock |
| `chaos` | doublons, retards, événements invalides : exerce la qualité et la quarantaine |
| `peak` | pic de commandes (règle `ORDER_SPIKE`) |
| `declines` | rafale de paiements refusés (règle `PAYMENT_FAILURE`) |
| `lowstock` | une référence passe sous le seuil (règle `LOW_STOCK`) |
| `restock` | réapprovisionnement d'une référence (`--product`) : résout l'alerte |
| `carts` | paniers de clients fictifs : abandonné, transformé en commande, vidé, récent, rouvert après commande (règle `CART_ABANDONED`, ADR-039) ; `--orders` = nombre de clients par cas |

## Vue d'ensemble
Outil de démonstration : publie des événements **synthétiques** (champ `synthetic`, exclus des rapports) pour montrer la charge (`peak`), les pannes, les doublons et événements invalides (`chaos`), le stock bas (`lowstock`) ou un flux régulier (`normal`).

## À savoir
- Les produits **990500 à 990511** sont la plage réservée aux données de test : ils n'altèrent pas le stock réel, mais leurs événements restent dans Kafka. **Ne supprimez jamais leurs alertes à la main** : Flink (qui recalcule depuis les événements) et Spark divergeraient ; réapprovisionnez-les par événements.
- La graine est fixe par défaut : deux exécutions avec la même graine réutilisent les mêmes `event_id` (le pipeline les dédoublonne). Utilisez une graine différente pour de nouveaux événements.
- `generate.py` s'importe aussi comme bibliothèque (`Gen`) dans les tests d'intégration.

Voir `docs/runbooks/data-platform.md`.

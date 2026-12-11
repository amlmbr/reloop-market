# Déplacement du disque virtuel de Docker de C: vers D: (2026-12-10) — contrôles avant et après

Opération demandée et approuvée par l'utilisateur ; réalisée par le réglage de Docker Desktop (VM resources > Disk image location), avec son propre déplacement de données. **Terminée : ne pas la refaire.**

| Contrôle | Avant | Après |
|---|---|---|
| Emplacement du disque | `C:\Users\lenovo\AppData\Local\Docker\wsl` | `D:\DockerDesktopData\DockerDesktopWSL` |
| Fichier `docker_data.vhdx` | 144 711 876 608 octets sur C: | 144 711 876 608 octets sur D: (modifié à l'instant : utilisé par Docker) ; **l'ancien fichier de C: n'existe plus** (supprimé par Docker après la copie) |
| Conteneurs / images / volumes | 44 / 34 / 158 | 44 / 34 / 158 |
| Espace libre sur C: | 19 Go | **156 Go** |
| Espace libre sur D: | 416 Go | 281 Go |
| Conteneurs arrêtés proprement avant l'opération | 43 arrêtés, 0 en marche | — |
| Pile après redémarrage (`up -d`, profils core, data, observability) | — | 26 conteneurs, tous sains |
| Données relues | — | `tests/integration/db` : **144 réussis** ; 4 rapports hebdomadaires, 5 211 incidents d'alerte, 70 commandes lisibles |

Notes : les profils `flink` et `orchestration` (Flink, Airflow) étaient arrêtés avant l'opération et n'ont pas été relancés à ce moment ; leurs commandes de démarrage sont dans `docs/matrice-finale-lambda-alertes-reporting.md`. L'accès de contrôle du bureau a servi uniquement à ouvrir les réglages de Docker Desktop.

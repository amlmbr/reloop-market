# ci/ — contrôle à chaque commit

Activation, une fois par copie du dépôt (réglage local à ce dépôt, rien de global) :

```powershell
git config core.hooksPath ci/hooks
```

Ensuite `git commit` lance `ci/run.py --staged` et refuse le commit si une étape échoue :

| Toujours | Si le commit touche… |
|---|---|
| secrets, en-têtes, types TypeScript (à jour avec l'OpenAPI), tests unitaires Python et JavaScript, tests de contrat | du Java, un `.proto` ou un `pom.xml` : JUnit (Maven dans Docker) |
| | `Backend/gateway/` : construction de l'image et `nginx -t` |

Vérifier sans committer :

```powershell
git hook run pre-commit
```

Tout, y compris intégration et navigateur (pile démarrée) :

```powershell
.venv\Scripts\python.exe ci\run.py --full
```

**Limites.** Un hook local se contourne (`git commit --no-verify`). `.github/workflows/ci.yml` rejoue ces contrôles côté serveur, mais
il ne tourne que si le dépôt est publié sur GitHub : il n'existe aujourd'hui aucun dépôt distant.

## Vue d'ensemble
Un **hook git** exécute à chaque commit : détection de secrets, en-têtes de code, types TypeScript, tests unitaires de tous les services, tests de contrat, et — si des fichiers Java ou `.proto` changent — **JUnit dans Docker (Java 21)**. Un commit n'est accepté que si tout est vert.


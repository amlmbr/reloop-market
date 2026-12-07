FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
# Derrière un intermédiaire TLS d'entreprise : déposer le PEM des autorités racine à côté du Dockerfile sous le nom `corporate-ca.pem`
# (jamais versionné : voir .gitignore) ; sans ce fichier, pip utilise les autorités par défaut.
COPY requirements.txt corporate-ca*.pem ./
RUN if [ -f corporate-ca.pem ]; then pip install --no-cache-dir --cert corporate-ca.pem -r requirements.txt; else pip install --no-cache-dir -r requirements.txt; fi
COPY app ./app
# Migrations (job Compose `migrate-assistant`) et modèles qu'elles décrivent.
COPY alembic.ini ./
COPY alembic ./alembic
# Corpus documentaire (procédures internes de démonstration, avec rôles autorisés en en-tête) : lu en lecture seule par la recherche lexicale.
COPY corpus ./corpus
# Utilisateur non privilégié ; secrets uniquement par variables d'environnement (ASSISTANT_PG_PASSWORD).
RUN useradd --system --uid 10001 assistant
USER assistant
EXPOSE 8007
HEALTHCHECK --interval=10s --timeout=3s --retries=10 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8007/health/live')"
CMD ["uvicorn", "--factory", "app.main:app_factory", "--host", "0.0.0.0", "--port", "8007"]

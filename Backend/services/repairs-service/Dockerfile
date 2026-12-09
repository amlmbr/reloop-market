FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
# Derrière un intermédiaire TLS d'entreprise : déposer le PEM des autorités racine à côté du Dockerfile sous le nom `corporate-ca.pem`
# (jamais versionné : voir .gitignore) ; sans ce fichier, pip utilise les autorités par défaut.
COPY requirements.txt corporate-ca*.pem ./
RUN if [ -f corporate-ca.pem ]; then pip install --no-cache-dir --cert corporate-ca.pem -r requirements.txt; else pip install --no-cache-dir -r requirements.txt; fi
# Stubs gRPC générés depuis le contrat du dépôt (contexte `contracts`, voir compose : additional_contexts) ; jamais versionnés.
COPY --from=contracts proto /tmp/proto
RUN python -m grpc_tools.protoc -I /tmp/proto --python_out=. --grpc_python_out=. inventory/v1/inventory.proto
COPY app ./app
# Migrations (job Compose `migrate-repairs`) et modèles qu'elles décrivent.
COPY alembic.ini ./
COPY alembic ./alembic
# Utilisateur non privilégié ; secrets uniquement par variables d'environnement (REPAIRS_PG_PASSWORD).
RUN useradd --system --uid 10001 repairs
USER repairs
EXPOSE 8006
HEALTHCHECK --interval=10s --timeout=3s --retries=10 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8006/health/live')"
CMD ["uvicorn", "--factory", "app.main:app_factory", "--host", "0.0.0.0", "--port", "8006"]

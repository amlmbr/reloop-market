"""Interface web d'Airflow pour la démonstration LOCALE : aucune authentification, accessible depuis ce PC seulement.

Compose publie le port sur 127.0.0.1 uniquement (jamais 0.0.0.0). Aucun compte n'est créé et aucun mot de passe n'existe : toute personne qui peut ouvrir
http://127.0.0.1:18085 est administratrice. Ne JAMAIS exposer ce service sur un réseau : mettre d'abord une vraie authentification (Keycloak, via OAuth).
"""
from flask_appbuilder.security.manager import AUTH_DB

AUTH_TYPE = AUTH_DB
AUTH_ROLE_PUBLIC = "Admin"

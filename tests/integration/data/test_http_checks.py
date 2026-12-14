"""`read_json` : statut vérifié avant le corps, diagnostic utile, aucun jeton ni secret dans le message. Tests sans la pile."""
import base64
import json
import time

import httpx
import pytest

from http_checks import read_json


def fake_token(expires_in: int) -> str:
    part = lambda data: base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")
    return f"{part({'alg': 'none'})}.{part({'exp': int(time.time()) + expires_in})}.signature"


def answer(status: int, token: str, **kwargs) -> httpx.Response:
    request = httpx.Request("GET", "http://insights/v1/reports/weekly-revenue/requests?limit=50", headers={"Authorization": f"Bearer {token}"})
    return httpx.Response(status, request=request, **kwargs)


def test_the_expected_status_returns_the_body():
    assert read_json(answer(200, fake_token(900), json={"items": []})) == {"items": []}


def test_a_401_says_the_token_expired_without_writing_it():
    token = fake_token(-120)
    with pytest.raises(AssertionError) as failure:
        read_json(answer(401, token, json={"detail": f"jeton refusé : {token}"}, headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}))
    message = str(failure.value)
    assert "HTTP 401" in message and "expiré depuis" in message and "/v1/reports/weekly-revenue/requests" in message and "invalid_token" in message
    assert token not in message and token.split(".")[1] not in message


def test_a_403_fails_and_shows_a_still_valid_token():
    with pytest.raises(AssertionError) as failure:
        read_json(answer(403, fake_token(600), json={"detail": "droit manquant", "password": "dummy-p4ss-du-test"}), 200, 202)
    message = str(failure.value)
    assert "HTTP 403" in message and "attendu 200 ou 202" in message and "valable encore" in message and "droit manquant" in message and "dummy-p4ss-du-test" not in message

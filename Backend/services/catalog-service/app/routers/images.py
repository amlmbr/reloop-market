"""Photographies de produits : envoi depuis le back-office, lecture publique, suppression (ADR-038).

  POST   /v1/catalog/products/{id}/images     envoi (multipart) ; rôles `admin` et `catalog_manager` ; l'image est validée, réduite et réencodée en JPEG ;
                                              IDEMPOTENT : l'identifiant dérive du produit et du contenu, la même photo envoyée deux fois (ou en même temps) n'existe qu'une fois
  GET    /v1/catalog/images/{image_id}        lecture PUBLIQUE (une balise <img> ne peut pas envoyer de jeton) ; le nom du fichier est un identifiant aléatoire
  DELETE /v1/catalog/products/{id}/images/{image_id}   retrait d'une image envoyée (le fichier est supprimé du compartiment)

Chaque image porte sa PROVENANCE (représentation, crédit, licence) : sans elle la boutique ne pourrait pas dire ce que la photo montre (docs/assets/README.md).
Sans stockage configuré ou joignable : 503 « stockage d'images indisponible » ; créer un produit SANS image n'en dépend jamais.
"""
from __future__ import annotations

import asyncio
import logging
import re

import json

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse

from ..security import AuthError, Principal
from ..exceptions import Conflict, NotFound, ValidationFailure
from ..services import library as rules
from ..services.images import REPRESENTATIONS

router = APIRouter(prefix="/v1/catalog", tags=["images"])
access_log = logging.getLogger("reloop.access")

WRITERS = ("admin", "catalog_manager")
IMAGE_ID = re.compile(r"^[0-9a-f]{32}$")
LIBRARY_ID = re.compile(r"^([0-9a-f]{32}|RL-PH-[0-9]{2,3})$")      # image importée, ou image du jeu de démonstration
URL_PREFIX = "/v1/catalog/images/"


class ProblemError(Exception):
    """Erreur rendue au format « Problem » (status, code, title, detail, correlation_id) : le même que la passerelle et les autres services, lisible par le client d'API."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def problem(status: int, code: str, message: str) -> ProblemError:
    return ProblemError(status, code, message)


async def problem_handler(request: Request, exc: ProblemError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, media_type="application/problem+json",
                        content={"status": exc.status, "code": exc.code, "title": exc.message, "detail": exc.message, "correlation_id": getattr(request.state, "correlation_id", None)})


def install(app: FastAPI) -> None:
    """Branche le routeur ET son rendu d'erreurs (à appeler une fois par application)."""
    app.add_exception_handler(ProblemError, problem_handler)
    app.include_router(router)


async def writer(request: Request) -> Principal:
    """Jeton exigé (401) puis rôle `admin` ou `catalog_manager` (403) : même règle que les mutations GraphQL ; un bouton masqué ne remplace pas ce contrôle."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    cid = request.state.correlation_id
    if scheme.lower() != "bearer" or not token:
        access_log.warning("refus 401", extra={"event": "authn_denied", "reason": "jeton absent", "path": request.url.path, "correlation_id": cid})
        raise HTTPException(401, "authentification requise", headers={"WWW-Authenticate": "Bearer"})
    try:
        principal: Principal = await asyncio.to_thread(request.app.state.validator.validate, token.strip())
    except AuthError as e:
        access_log.warning("refus 401", extra={"event": "authn_denied", "reason": str(e), "path": request.url.path, "correlation_id": cid})
        raise HTTPException(401, "jeton invalide ou expiré", headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}) from e
    if not principal.has_any(*WRITERS):
        access_log.warning("refus 403", extra={"event": "authz_denied", "sub": principal.subject, "action": request.url.path, "roles": sorted(principal.roles), "correlation_id": cid})
        raise HTTPException(403, "Droit insuffisant pour cette opération")
    return principal


def store(request: Request):
    images = request.app.state.images
    if images is None:
        raise problem(503, "image_storage_unavailable", "Stockage d'images indisponible : le produit peut être créé sans photographie.")
    return images


def public(entry: dict, image_id: str) -> dict:
    """Forme publique (camelCase, comme `ProductImage` du contrat) d'une image enregistrée."""
    return {"id": image_id, "path": entry["path"], "assetId": entry.get("asset_id"), "alt": entry.get("alt"), "source": entry.get("source"), "license": entry.get("license"),
            "credit": entry.get("credit"), "representation": entry.get("representation"), "isPlaceholder": bool(entry.get("is_placeholder")), "width": entry.get("width"), "height": entry.get("height")}


def text(name: str, value: str, limit: int, required: bool = True) -> str:
    value = (value or "").strip()
    if required and not value:
        raise problem(422, "missing_field", f"Le champ « {name} » est obligatoire.")
    if len(value) > limit:
        raise problem(422, "field_too_long", f"Le champ « {name} » dépasse {limit} caractères.")
    return value


@router.post("/products/{product_id}/images", status_code=201)
async def upload(request: Request, product_id: int, file: UploadFile | None = File(None), representation: str = Form(""), alt: str = Form(""),
                 credit: str = Form(""), license: str = Form(""), source: str = Form(""), title: str = Form(""), description: str = Form(""),
                 author: str = Form(""), manufacturer: str = Form(""), model: str = Form("")):
    # Champs facultatifs POUR FASTAPI, obligatoires ici : la validation du formulaire par le framework précéderait l'authentification (un appelant anonyme recevrait alors la liste des champs attendus).
    principal = await writer(request)
    if file is None:
        raise problem(422, "missing_field", "Le champ « file » est obligatoire.")
    store(request)
    if representation not in REPRESENTATIONS:
        raise problem(422, "bad_representation", "La représentation doit être « instance », « model » ou « family ».")
    alt, credit, license = text("texte alternatif", alt, 300), text("crédit", credit, 200), text("licence", license, 200)
    source = text("source", source, 300, required=False)
    service = request.app.state.service
    product = await service.get(product_id)
    if product is None:
        raise problem(404, "product_not_found", "Produit introuvable.")
    if product.get("archived_at"):
        raise problem(409, "product_archived", "Un produit archivé ne reçoit plus de photographie.")
    current = list(product.get("images") or [])
    if len(current) >= request.app.state.settings.image_max_per_product:
        raise problem(409, "too_many_images", f"Au plus {request.app.state.settings.image_max_per_product} photographies par produit.")
    # L'image envoyée depuis une fiche rejoint la bibliothèque (réutilisable), classée avec le secteur et la catégorie de la fiche.
    values = {"title": title.strip() or alt[:120], "description": description, "alt": alt, "representation": representation, "license": license, "credit": credit, "source": source,
              "author": author, "manufacturer": manufacturer, "model": model, "sectors": [product["sector"]] if product.get("sector") else [],
              "categories": [product["category"]] if product.get("category") else []}
    try:
        metadata = await rules.clean_metadata(values, service.referentials)
    except ValidationFailure as e:
        raise problem(422, "invalid", str(e)) from None
    from .library import store_file                       # import local : library.py importe ce module
    document, _ = await store_file(request, file, metadata, principal.subject)
    image_id = document["_id"]
    existing = next((i for i in current if rules.same_image(i, image_id)), None)
    if existing is not None:
        return Response(content=json.dumps(public(existing, image_id)), media_type="application/json", status_code=200, headers={"Idempotent-Replay": "true"})
    entry = rules.product_entry(document)
    try:
        await service.update(product_id, {"images": current + [entry]}, product["version"])
    except (Conflict, NotFound) as e:
        fresh = await service.get(product_id)                                          # un envoi identique simultané a peut-être déjà gagné : alors tout va bien
        won = next((i for i in (fresh or {}).get("images", []) if rules.same_image(i, image_id)), None)
        if won is not None:
            return Response(content=json.dumps(public(won, image_id)), media_type="application/json", status_code=200, headers={"Idempotent-Replay": "true"})
        raise problem(409 if isinstance(e, Conflict) else 404, "product_changed", "La fiche a été modifiée : rechargez-la puis recommencez.") from None
    access_log.info("image ajoutée", extra={"event": "image_added", "sub": principal.subject, "product_id": product_id, "image": image_id, "correlation_id": request.state.correlation_id})
    return Response(content=json.dumps(public(entry, image_id)), media_type="application/json", status_code=201)


@router.api_route("/images/{image_id}.jpg", methods=["GET", "HEAD"])
async def read(request: Request, image_id: str):
    images = store(request)
    if not IMAGE_ID.fullmatch(image_id):
        raise problem(404, "image_not_found", "Image introuvable.")
    try:
        data = await images.get(f"{image_id}.jpg")
    except Exception:  # noqa: BLE001
        raise problem(503, "image_storage_unavailable", "Stockage d'images indisponible.") from None
    if data is None:
        raise problem(404, "image_not_found", "Image introuvable.")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})


@router.delete("/products/{product_id}/images/{image_id}", status_code=204)
async def remove(request: Request, product_id: int, image_id: str):
    """Retire l'ASSOCIATION. Une image de la bibliothèque (partagée) et son fichier sont conservés ; seul un ancien envoi hors bibliothèque, que plus aucune fiche n'affiche, est effacé."""
    await writer(request)
    if not LIBRARY_ID.fullmatch(image_id):
        raise problem(404, "image_not_found", "Image introuvable.")
    service, media = request.app.state.service, request.app.state.media
    product = await service.get(product_id)
    if product is None:
        raise problem(404, "product_not_found", "Produit introuvable.")
    kept = [i for i in (product.get("images") or []) if not rules.same_image(i, image_id)]
    if len(kept) == len(product.get("images") or []):
        raise problem(404, "image_not_found", "Cette image n'est pas associée à ce produit.")
    try:
        await service.update(product_id, {"images": kept}, product["version"])
    except Conflict:
        raise problem(409, "product_changed", "La fiche a été modifiée : rechargez-la puis recommencez.") from None
    if IMAGE_ID.fullmatch(image_id) and await media.get(image_id) is None and not await media.used_by(image_id, f"{URL_PREFIX}{image_id}.jpg"):
        try:
            await store(request).delete(f"{image_id}.jpg")
        except Exception:  # noqa: BLE001 : la référence est déjà retirée ; un fichier orphelin est sans effet visible
            access_log.warning("fichier d'image non supprimé", extra={"event": "image_delete_failed", "image": image_id})
    return Response(status_code=204)

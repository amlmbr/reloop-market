"""Bibliothèque d'images partagée et référentiels métier (secteurs, catégories, natures).

  GET    /v1/catalog/referentials                    lecture : tout rôle connecté ; avec le nombre de produits publiés par secteur (ce qui est PRÉSENT, distinct de ce qui est accueilli)
  POST   /v1/catalog/referentials/{kind}             ajout d'un secteur, d'une catégorie ou d'une nature (administration)
  PATCH  /v1/catalog/referentials/{kind}/{code}      libellé, priorité, activation (administration)
  GET    /v1/catalog/library                         images, filtrées et paginées (admin, catalog_manager)
  POST   /v1/catalog/library                         import (multipart) ; la même image envoyée deux fois n'existe qu'une fois ; provenance et droits obligatoires
  PATCH  /v1/catalog/library/{id}                    métadonnées
  DELETE /v1/catalog/library/{id}                    seulement si AUCUN produit ne l'affiche
  POST   /v1/catalog/products/{id}/images/library    associe une image de la bibliothèque à une fiche (`replace` : remplace les images de la fiche)
"""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict

from ..exceptions import Conflict, NotFound, ValidationFailure
from ..services import library as rules
from ..services.images import ImageRejected, process_image
from .images import problem, store, writer

router = APIRouter(prefix="/v1/catalog", tags=["library"])
access_log = logging.getLogger("reloop.access")
READERS = ("admin", "catalog_manager", "analyst", "logistics", "sales", "customer", "service_account", "courier")


async def _principal(request: Request, roles: tuple[str, ...]):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "authentification requise", headers={"WWW-Authenticate": "Bearer"})
    try:
        principal = await asyncio.to_thread(request.app.state.validator.validate, token.strip())
    except Exception as e:  # noqa: BLE001 (AuthError)
        raise HTTPException(401, "jeton invalide ou expiré", headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}) from e
    if not principal.has_any(*roles):
        access_log.warning("refus 403", extra={"event": "authz_denied", "sub": principal.subject, "action": request.url.path, "roles": sorted(principal.roles)})
        raise HTTPException(403, "Droit insuffisant pour cette opération")
    return principal


def _invalid(e: Exception):
    if isinstance(e, ValidationFailure):
        return problem(422, "invalid", str(e))
    if isinstance(e, Conflict):
        return problem(409, "conflict", str(e))
    return problem(404, "not_found", str(e))


class NewReferential(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    label: str
    label_en: str | None = None
    priority: int = 500


class ReferentialChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = None
    label_en: str | None = None
    priority: int | None = None
    active: bool | None = None


class Attach(BaseModel):
    model_config = ConfigDict(extra="forbid")
    image_id: str
    replace: bool = False


class MetadataChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = None
    description: str | None = None
    alt: str | None = None
    representation: str | None = None
    license: str | None = None
    credit: str | None = None
    source: str | None = None
    author: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    sectors: list[str] | None = None
    categories: list[str] | None = None


def _entry(e: dict, counts: dict[str, int]) -> dict:
    out = {"code": e["code"].upper(), "label": e["label"], "labelEn": e.get("label_en") or e["label"], "priority": e["priority"], "active": bool(e.get("active", True))}
    if e["kind"] == "sector":
        out["productCount"] = counts.get(e["code"], 0)
    return out


@router.get("/referentials")
async def referentials(request: Request):
    principal = await _principal(request, READERS)
    service = request.app.state.service
    counts = await service.published_by_sector()
    rows = await service.referentials.entries()
    if not principal.has_any("admin", "catalog_manager"):
        rows = [r for r in rows if r.get("active", True)]
    return {"sectors": [_entry(r, counts) for r in rows if r["kind"] == "sector"], "categories": [_entry(r, counts) for r in rows if r["kind"] == "category"],
            "natures": [_entry(r, counts) for r in rows if r["kind"] == "nature"]}


@router.post("/referentials/{kind}", status_code=201)
async def add_referential(request: Request, kind: str):
    await _principal(request, ("admin",))
    body = _body(NewReferential, await request.body())
    try:
        entry = await request.app.state.service.referentials.create(kind, body.code, body.label, body.label_en, body.priority)
    except (ValidationFailure, Conflict) as e:
        raise _invalid(e) from None
    return _entry(entry, {})


@router.patch("/referentials/{kind}/{code}")
async def change_referential(request: Request, kind: str, code: str):
    await _principal(request, ("admin",))
    body = _body(ReferentialChange, await request.body())
    try:
        entry = await request.app.state.service.referentials.change(kind, code, body.model_dump(exclude_none=True))
    except (ValidationFailure, NotFound) as e:
        raise _invalid(e) from None
    return _entry(entry, {})


def _body(model: type[BaseModel], raw: bytes):
    """Corps JSON lu APRÈS le contrôle d'identité : un appelant anonyme ne reçoit jamais la liste des champs attendus."""
    try:
        return model.model_validate(json.loads(raw or b"{}"))
    except Exception:  # noqa: BLE001 (JSON illisible ou champs inattendus)
        raise problem(422, "invalid", "Corps de requête invalide : " + ", ".join(model.model_fields)) from None


@router.get("/library")
async def browse(request: Request, sector: str = "", category: str = "", representation: str = "", manufacturer: str = "", model: str = "", q: str = "", page: int = 1, page_size: int = 24):
    await writer(request)
    if page < 1 or not 1 <= page_size <= rules.MAX_PAGE_SIZE:
        raise problem(422, "invalid", f"page ≥ 1 et 1 ≤ page_size ≤ {rules.MAX_PAGE_SIZE}")
    media = request.app.state.media
    filters = {"sector": sector.strip().lower(), "category": category.strip().lower(), "representation": representation.strip(), "manufacturer": manufacturer.strip(),
               "model": model.strip(), "q": q.strip()[:80]}
    items, total = await media.find(filters, page, page_size)
    return {"total": total, "page": page, "page_size": page_size, "facets": await media.facets(),
            "items": [rules.public(d, await media.used_by(d["_id"], d["path"])) for d in items]}


@router.post("/library", status_code=201)
async def import_image(request: Request, file: UploadFile | None = File(None), title: str = Form(""), description: str = Form(""), alt: str = Form(""), representation: str = Form(""),
                       license: str = Form(""), credit: str = Form(""), source: str = Form(""), author: str = Form(""), manufacturer: str = Form(""), model: str = Form(""),
                       sectors: str = Form(""), categories: str = Form(""), rights_declared: str = Form("")):
    principal = await writer(request)
    if file is None:
        raise problem(422, "missing_field", "Le champ « file » est obligatoire.")
    if rights_declared.strip().lower() not in ("true", "1", "on"):
        raise problem(422, "rights_required", "Déclarez que vous disposez du droit d'utiliser cette image (rights_declared).")
    values = {"title": title, "description": description, "alt": alt, "representation": representation, "license": license, "credit": credit, "source": source,
              "author": author, "manufacturer": manufacturer, "model": model, "sectors": sectors, "categories": categories}
    try:
        metadata = await rules.clean_metadata(values, request.app.state.service.referentials)
    except ValidationFailure as e:
        raise _invalid(e) from None
    document, created = await store_file(request, file, metadata, principal.subject)
    media = request.app.state.media
    return Response(content=json.dumps(rules.public(document, await media.used_by(document["_id"], document["path"]))), media_type="application/json", status_code=201 if created else 200)


async def store_file(request: Request, file: UploadFile, metadata: dict, subject: str) -> tuple[dict, bool]:
    """Valide et réencode le fichier, puis l'enregistre une seule fois. (document, créé ?) ; l'image déjà présente garde ses métadonnées."""
    settings, images, media = request.app.state.settings, store(request), request.app.state.media
    raw = await file.read(settings.image_max_bytes + 1)
    if len(raw) > settings.image_max_bytes:
        raise problem(413, "too_large", f"Le fichier dépasse {settings.image_max_bytes // 1_000_000} Mo.")
    try:
        processed = await asyncio.to_thread(process_image, raw, max_bytes=settings.image_max_bytes, max_side=settings.image_max_side, max_pixels=settings.image_max_pixels)
    except ImageRejected as e:
        raise problem(415 if e.code == "unsupported" else 422, e.code, e.message) from None
    image_id = rules.content_id(processed.content)
    existing = await media.get(image_id)
    if existing is not None:
        return existing, False
    try:
        await images.put(f"{image_id}.jpg", processed.content, "image/jpeg")
    except Exception as e:  # noqa: BLE001 : MinIO injoignable ou refus de droits
        access_log.error("stockage d'image indisponible", extra={"event": "image_store_error", "error": type(e).__name__})
        raise problem(503, "image_storage_unavailable", "Stockage d'images indisponible : le produit peut être créé sans photographie.") from None
    document = rules.new_document(image_id, metadata, processed.width, processed.height, subject)
    if not await media.insert(document):
        return await media.get(image_id), False
    access_log.info("image importée dans la bibliothèque", extra={"event": "image_imported", "sub": subject, "image": image_id})
    return document, True


@router.patch("/library/{image_id}")
async def change_image(request: Request, image_id: str):
    await writer(request)
    body = _body(MetadataChange, await request.body())
    media = request.app.state.media
    try:
        sets = await rules.clean_metadata(body.model_dump(exclude_none=True), request.app.state.service.referentials, partial=True)
    except ValidationFailure as e:
        raise _invalid(e) from None
    if await media.get(image_id) is None:
        raise problem(404, "image_not_found", "Image introuvable dans la bibliothèque.")
    updated = await media.update(image_id, sets)
    return rules.public(updated, await media.used_by(image_id, updated["path"]))


@router.delete("/library/{image_id}", status_code=204)
async def delete_image(request: Request, image_id: str):
    await writer(request)
    media = request.app.state.media
    document = await media.get(image_id)
    if document is None:
        raise problem(404, "image_not_found", "Image introuvable dans la bibliothèque.")
    used = await media.used_by(image_id, document["path"])
    if used:
        raise problem(409, "image_in_use", f"Image affichée par {len(used)} produit(s) : retirez-la d'abord de ces fiches.")
    if document.get("origin") == "seed":
        raise problem(409, "image_managed", "Image du jeu de démonstration : elle serait recréée au prochain chargement.")
    await media.delete(image_id)
    try:
        await store(request).delete(f"{image_id}.jpg")
    except Exception:  # noqa: BLE001 : l'entrée est retirée ; un fichier orphelin est sans effet visible
        access_log.warning("fichier d'image non supprimé", extra={"event": "image_delete_failed", "image": image_id})
    return Response(status_code=204)


@router.post("/products/{product_id}/images/library", status_code=201)
async def attach(request: Request, product_id: int):
    await writer(request)
    body = _body(Attach, await request.body())
    media, service = request.app.state.media, request.app.state.service
    document = await media.get(body.image_id)
    if document is None:
        raise problem(404, "image_not_found", "Image introuvable dans la bibliothèque.")
    product = await service.get(product_id)
    if product is None:
        raise problem(404, "product_not_found", "Produit introuvable.")
    if product.get("archived_at"):
        raise problem(409, "product_archived", "Un produit archivé ne reçoit plus de photographie.")
    current = list(product.get("images") or [])
    present = any(rules.same_image(i, document["_id"]) for i in current)
    images = [rules.product_entry(document)] if body.replace else current if present else current + [rules.product_entry(document)]
    if len(images) > request.app.state.settings.image_max_per_product:
        raise problem(409, "too_many_images", f"Au plus {request.app.state.settings.image_max_per_product} photographies par produit.")
    status = 200 if present and not body.replace else 201
    if images != current:
        try:
            await service.update(product_id, {"images": images}, product["version"])
        except Conflict:
            fresh = list(((await service.get(product_id)) or {}).get("images") or [])         # la même association demandée au même instant a peut-être gagné
            done = [rules.same_image(i, document["_id"]) for i in fresh]
            if not (any(done) and (not body.replace or len(done) == 1)):
                raise problem(409, "product_changed", "La fiche a été modifiée : rechargez-la puis recommencez.") from None
            status = 200
    return Response(content=json.dumps(rules.public(document, await media.used_by(document["_id"], document["path"]))), media_type="application/json", status_code=status)

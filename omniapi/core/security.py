"""Clés d'API pour les services qui viennent lire les données, et protection du tableau de bord."""

import ipaddress
import secrets

from fastapi import HTTPException, Request

from . import db


def new_key(name):
    key = "omni_" + secrets.token_urlsafe(24)
    db.x("INSERT INTO api_keys(name, key, created_at) VALUES(?,?,?)", (name or "Sans nom", key, db.now()))
    return key


def list_keys():
    return db.q("SELECT id, name, key, created_at, last_used FROM api_keys ORDER BY id")


def delete_key(kid):
    db.x("DELETE FROM api_keys WHERE id=?", (kid,))


def require_key(request: Request):
    """Accepte la clé dans l'en-tête X-API-Key, en Bearer, ou dans l'URL (?key=…) pour les outils simples
    comme IMPORTDATA de Google Sheets."""
    key = request.headers.get("x-api-key") or request.query_params.get("key")
    auth = request.headers.get("authorization", "")
    if not key and auth.lower().startswith("bearer "):
        key = auth[7:].strip()
    if not key:
        raise HTTPException(401, "Clé d'API manquante (en-tête X-API-Key ou paramètre ?key=)")
    rows = db.q("SELECT id FROM api_keys WHERE key=?", (key,))
    if not rows:
        raise HTTPException(403, "Clé d'API invalide")
    db.x("UPDATE api_keys SET last_used=? WHERE id=?", (db.now(), rows[0]["id"]))
    return key


def local_only(request: Request):
    """Le tableau de bord n'est accessible que depuis le PC lui-même."""
    host = request.client.host if request.client else ""
    try:
        if ipaddress.ip_address(host).is_loopback:
            return True
    except ValueError:
        if host in ("localhost", "testclient"):
            return True
    raise HTTPException(403, "Le tableau de bord n'est accessible que depuis le PC où tourne OmniAPI.")

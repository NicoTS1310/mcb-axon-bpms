import json
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from cryptography.fernet import InvalidToken
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.integrations.common import categorize_message, token_cipher
from app.models import ConnectedAccount, User

OUTLOOK_SCOPES = "openid profile offline_access User.Read Mail.Read"


def _token_url() -> str:
    tenant = settings.microsoft_tenant_id.strip() or "common"
    return f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"


def _post_form(url: str, values: dict[str, str]) -> dict:
    request = Request(url, data=urlencode(values).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urlopen(request, timeout=20) as response:
            return json.loads(response.read())
    except HTTPError as error:
        try:
            detail = json.loads(error.read()).get("error_description", "")
        except (ValueError, AttributeError):
            detail = ""
        raise HTTPException(status_code=502, detail=f"Microsoft rechazó la autorización: {detail[:300] or 'verifica el registro de Entra'}") from None
    except (URLError, TimeoutError):
        raise HTTPException(status_code=502, detail="No se pudo contactar con Microsoft identity platform") from None


def _graph_get(path: str, access_token: str) -> dict:
    request = Request(
        f"https://graph.microsoft.com/v1.0/{path}",
        headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=20) as response:
            return json.loads(response.read())
    except HTTPError as error:
        raise HTTPException(status_code=502, detail=f"Microsoft Graph devolvió HTTP {error.code}") from None
    except (URLError, TimeoutError):
        raise HTTPException(status_code=502, detail="No se pudo leer el correo desde Microsoft Graph") from None


def _graph_binary(path: str, access_token: str) -> bytes:
    request = Request(f"https://graph.microsoft.com/v1.0/{path}", headers={"Authorization": f"Bearer {access_token}"})
    try:
        with urlopen(request, timeout=30) as response:
            return response.read()
    except HTTPError as error:
        raise HTTPException(status_code=502, detail=f"Microsoft Graph devolvió HTTP {error.code} al leer el adjunto") from None
    except (URLError, TimeoutError):
        raise HTTPException(status_code=502, detail="No se pudo descargar el adjunto desde Microsoft Graph") from None


def _seal_token_data(token_data: dict) -> str:
    return token_cipher().encrypt(json.dumps(token_data).encode()).decode()


def _open_token_data(account: ConnectedAccount) -> dict:
    try:
        decrypted = token_cipher().decrypt(account.encrypted_credentials.encode()).decode()
        return json.loads(decrypted)
    except (InvalidToken, ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="No se pudieron descifrar las credenciales de Outlook") from None


def _store_tokens(db: Session, user: User, email: str, token_data: dict) -> None:
    account = db.query(ConnectedAccount).filter_by(user_id=user.id, provider="outlook").first()
    if account is None:
        account = ConnectedAccount(user_id=user.id, provider="outlook", email=email)
        db.add(account)
    account.email = email
    account.encrypted_credentials = _seal_token_data(token_data)
    db.commit()


def complete_authorization(db: Session, user: User, code: str) -> None:
    token_data = _post_form(_token_url(), {
        "client_id": settings.microsoft_client_id,
        "client_secret": settings.microsoft_client_secret,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": settings.microsoft_redirect_uri,
        "scope": OUTLOOK_SCOPES,
    })
    profile = _graph_get("me?$select=mail,userPrincipalName", token_data["access_token"])
    email = profile.get("mail") or profile.get("userPrincipalName")
    if not email:
        raise HTTPException(status_code=502, detail="Microsoft Graph no devolvió el correo de la cuenta")
    token_data["expires_at"] = int(time.time()) + int(token_data.get("expires_in", 3600))
    _store_tokens(db, user, email, token_data)


def _access_token(db: Session, account: ConnectedAccount) -> str:
    token_data = _open_token_data(account)
    if int(token_data.get("expires_at", 0)) > int(time.time()) + 60:
        return token_data["access_token"]
    refresh_token = token_data.get("refresh_token")
    if not refresh_token:
        raise HTTPException(status_code=401, detail="Reconecta la cuenta de Outlook para renovar el acceso")
    refreshed = _post_form(_token_url(), {
        "client_id": settings.microsoft_client_id,
        "client_secret": settings.microsoft_client_secret,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "scope": OUTLOOK_SCOPES,
    })
    refreshed["refresh_token"] = refreshed.get("refresh_token", refresh_token)
    refreshed["expires_at"] = int(time.time()) + int(refreshed.get("expires_in", 3600))
    account.encrypted_credentials = _seal_token_data(refreshed)
    db.commit()
    return refreshed["access_token"]


def list_messages(db: Session, user: User, limit: int = 50) -> dict:
    account = db.query(ConnectedAccount).filter_by(user_id=user.id, provider="outlook").first()
    if account is None:
        return {"connected": False, "email": None, "messages": []}
    access_token = _access_token(db, account)
    query = urlencode({"$top": str(min(max(limit, 1), 100)), "$select": "id,subject,from,receivedDateTime,bodyPreview,isRead,hasAttachments"})
    data = _graph_get(f"me/messages?{query}", access_token)
    messages = []
    for item in data.get("value", []):
        sender = item.get("from", {}).get("emailAddress", {}).get("address", "Remitente desconocido")
        subject = item.get("subject") or "(Sin asunto)"
        snippet = item.get("bodyPreview", "")
        received = item.get("receivedDateTime", "")
        attachment = bool(item.get("hasAttachments", False))
        messages.append({
            "id": item["id"],
            "sender": sender,
            "subject": subject,
            "snippet": snippet,
            "received_at": received,
            "category": categorize_message(subject, snippet, attachment),
            "unread": not item.get("isRead", True),
            "has_attachments": attachment,
        })
    messages.sort(key=lambda message: message["received_at"], reverse=True)
    return {"connected": True, "email": account.email, "messages": messages}


def list_attachments(db: Session, user: User, message_id: str) -> list[dict]:
    account = db.query(ConnectedAccount).filter_by(user_id=user.id, provider="outlook").first()
    if account is None:
        raise HTTPException(status_code=404, detail="No hay una cuenta Outlook conectada")
    access_token = _access_token(db, account)
    message = quote(message_id, safe="")
    result = _graph_get(f"me/messages/{message}/attachments?$select=id,name,contentType,size,isInline", access_token)
    return [{
        "id": item["id"],
        "name": item.get("name", "Adjunto"),
        "content_type": item.get("contentType", "application/octet-stream"),
        "size_bytes": item.get("size", 0),
    } for item in result.get("value", []) if item.get("@odata.type", "#microsoft.graph.fileAttachment").endswith("fileAttachment")]


def download_attachment(db: Session, user: User, message_id: str, attachment_id: str) -> tuple[bytes, dict]:
    attachments = list_attachments(db, user, message_id)
    metadata = next((item for item in attachments if item["id"] == attachment_id), None)
    if metadata is None:
        raise HTTPException(status_code=404, detail="El adjunto no pertenece a este correo")
    account = db.query(ConnectedAccount).filter_by(user_id=user.id, provider="outlook").first()
    access_token = _access_token(db, account)
    path = f"me/messages/{quote(message_id, safe='')}/attachments/{quote(attachment_id, safe='')}/$value"
    return _graph_binary(path, access_token), metadata
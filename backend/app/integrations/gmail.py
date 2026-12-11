import json
import base64
from datetime import datetime, timezone
from email.utils import parseaddr

from cryptography.fernet import InvalidToken
from fastapi import HTTPException
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from sqlalchemy.orm import Session

from app.config import settings
from app.integrations.common import categorize_message, token_cipher
from app.models import ConnectedAccount, User

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


def _encrypt(credentials: Credentials) -> str:
    return token_cipher().encrypt(credentials.to_json().encode()).decode()


def _credentials(account: ConnectedAccount) -> Credentials:
    try:
        raw = token_cipher().decrypt(account.encrypted_credentials.encode()).decode()
        credentials = Credentials.from_authorized_user_info(json.loads(raw), GMAIL_SCOPES)
    except (InvalidToken, ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="No se pudieron descifrar las credenciales de Gmail") from None
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
    return credentials


def _has_attachment(payload: dict) -> bool:
    return bool(payload.get("filename")) or any(_has_attachment(part) for part in payload.get("parts", []))


def _attachment_metadata(payload: dict) -> list[dict]:
    found = []
    for part in payload.get("parts", []):
        filename = part.get("filename")
        body = part.get("body", {})
        attachment_id = body.get("attachmentId")
        if filename and attachment_id:
            found.append({"id": attachment_id, "name": filename, "content_type": part.get("mimeType", "application/octet-stream"), "size_bytes": body.get("size", 0)})
        found.extend(_attachment_metadata(part))
    return found


def list_messages(db: Session, user: User, limit: int = 50) -> dict:
    account = db.query(ConnectedAccount).filter_by(user_id=user.id, provider="gmail").first()
    if account is None:
        return {"connected": False, "email": None, "messages": []}
    credentials = _credentials(account)
    if credentials.token:
        account.encrypted_credentials = _encrypt(credentials)
        db.commit()
    service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    listed = service.users().messages().list(userId="me", maxResults=min(max(limit, 1), 100)).execute()
    messages = []
    for item in listed.get("messages", []):
        message = service.users().messages().get(
            userId="me",
            id=item["id"],
            format="full",
            fields="id,snippet,internalDate,labelIds,payload(headers,filename,mimeType,body(attachmentId,size),parts(filename,mimeType,body(attachmentId,size),parts))",
        ).execute()
        payload = message.get("payload", {})
        headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
        sender = parseaddr(headers.get("from", ""))[0] or headers.get("from", "Remitente desconocido")
        subject = headers.get("subject", "(Sin asunto)")
        timestamp = int(message.get("internalDate", "0")) / 1000
        received = datetime.fromtimestamp(timestamp, timezone.utc).isoformat() if timestamp else ""
        attachment = _has_attachment(payload)
        snippet = message.get("snippet", "")
        attachments = _attachment_metadata(payload)
        messages.append({"id": message["id"], "sender": sender, "subject": subject, "snippet": snippet,
                         "received_at": received, "category": categorize_message(subject, snippet, attachment),
                 "unread": "UNREAD" in message.get("labelIds", []), "has_attachments": attachment,
                 "attachments": attachments})
    messages.sort(key=lambda item: item["received_at"], reverse=True)
    return {"connected": True, "email": account.email, "messages": messages}


def download_attachment(db: Session, user: User, message_id: str, attachment_id: str) -> tuple[bytes, str, str]:
    account = db.query(ConnectedAccount).filter_by(user_id=user.id, provider="gmail").first()
    if account is None:
        raise HTTPException(status_code=404, detail="No hay una cuenta Gmail conectada")
    credentials = _credentials(account)
    service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    try:
        result = service.users().messages().attachments().get(
            userId="me", messageId=message_id, id=attachment_id
        ).execute()
        message = service.users().messages().get(
            userId="me", id=message_id, format="full", fields="payload(filename,mimeType,body(attachmentId,size),parts(filename,mimeType,body(attachmentId,size),parts))"
        ).execute()
    except Exception as error:
        raise HTTPException(status_code=404, detail="No se encontró el adjunto en este correo") from error
    metadata = next((item for item in _attachment_metadata(message.get("payload", {})) if item["id"] == attachment_id), None)
    if metadata is None:
        raise HTTPException(status_code=404, detail="El adjunto no pertenece a este correo")
    encoded = result.get("data", "")
    try:
        content = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    except (ValueError, TypeError):
        raise HTTPException(status_code=502, detail="Google devolvió un adjunto con formato inválido") from None
    return content, metadata["name"], metadata["content_type"]


def save_account(db: Session, user: User, credentials: Credentials) -> None:
    service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    profile = service.users().getProfile(userId="me").execute()
    account = db.query(ConnectedAccount).filter_by(user_id=user.id, provider="gmail").first()
    if account is None:
        account = ConnectedAccount(user_id=user.id, provider="gmail", email=profile["emailAddress"])
        db.add(account)
    account.email = profile["emailAddress"]
    account.encrypted_credentials = _encrypt(credentials)
    db.commit()
import secrets
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from fastapi.responses import Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.integrations.outlook import OUTLOOK_SCOPES, complete_authorization, download_attachment, list_attachments, list_messages
from app.models import User
from app.schemas import InboxResponse
from app.security import get_current_user

router = APIRouter(prefix="/api/outlook", tags=["outlook"])
state_signer = URLSafeTimedSerializer(settings.secret_key, salt="axon-outlook-oauth")


def _validate_config() -> None:
    if not settings.microsoft_client_id or not settings.microsoft_client_secret:
        raise HTTPException(status_code=503, detail="Configura MICROSOFT_CLIENT_ID y MICROSOFT_CLIENT_SECRET")


@router.get("/connect")
def connect(user: User = Depends(get_current_user)):
    _validate_config()
    state = state_signer.dumps({"user_id": user.id, "nonce": secrets.token_urlsafe(24)})
    tenant = settings.microsoft_tenant_id.strip() or "common"
    query = urlencode({
        "client_id": settings.microsoft_client_id,
        "response_type": "code",
        "redirect_uri": settings.microsoft_redirect_uri,
        "response_mode": "query",
        "scope": OUTLOOK_SCOPES,
        "state": state,
        "prompt": "select_account",
    })
    return {"authorization_url": f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize?{query}"}


@router.get("/callback")
def callback(
    code: str | None = Query(default=None),
    state: str = Query(...),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    if error:
        raise HTTPException(status_code=400, detail=f"Microsoft canceló la conexión: {error}")
    if not code:
        raise HTTPException(status_code=400, detail="Microsoft no devolvió un código de autorización")
    try:
        state_data = state_signer.loads(state, max_age=600)
    except (BadSignature, SignatureExpired):
        raise HTTPException(status_code=400, detail="La solicitud venció; inicia la conexión de Outlook de nuevo") from None
    user = db.get(User, int(state_data["user_id"]))
    if user is None:
        raise HTTPException(status_code=400, detail="No se encontró el usuario que inició la conexión")
    _validate_config()
    complete_authorization(db, user, code)
    return RedirectResponse(f"{settings.frontend_url.rstrip('/')}/?connected=outlook")


@router.get("/messages", response_model=InboxResponse)
def messages(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return list_messages(db, user, limit)


@router.get("/messages/{message_id}/attachments")
def attachments(message_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return list_attachments(db, user, message_id)


@router.get("/messages/{message_id}/attachments/{attachment_id}")
def attachment(message_id: str, attachment_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    content, metadata = download_attachment(db, user, message_id, attachment_id)
    content_type = metadata["content_type"]
    safe_preview_types = {"application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp"}
    disposition = "inline" if content_type in safe_preview_types else "attachment"
    return Response(content, media_type=content_type, headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(metadata['name'], safe='')}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from fastapi.responses import Response
from google_auth_oauthlib.flow import Flow
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.integrations.gmail import GMAIL_SCOPES, download_attachment, list_messages, save_account
from app.models import User
from app.schemas import InboxResponse
from app.security import get_current_user

router = APIRouter(prefix="/api/gmail", tags=["gmail"])
state_signer = URLSafeTimedSerializer(settings.secret_key, salt="axon-gmail-oauth")


def _flow(state: str | None = None) -> Flow:
    if not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(status_code=503, detail="Configura GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET")
    config = {"web": {"client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
              "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": "https://oauth2.googleapis.com/token"}}
    flow = Flow.from_client_config(config, scopes=GMAIL_SCOPES, state=state)
    flow.redirect_uri = settings.google_redirect_uri
    return flow


@router.get("/connect")
def connect(user: User = Depends(get_current_user)):
    flow = _flow()
    state = state_signer.dumps({"user_id": user.id})
    url, _ = flow.authorization_url(state=state, access_type="offline", include_granted_scopes="true", prompt="consent")
    return {"authorization_url": url}


@router.get("/callback")
def callback(code: str = Query(...), state: str = Query(...), db: Session = Depends(get_db)):
    try:
        data = state_signer.loads(state, max_age=600)
    except (BadSignature, SignatureExpired):
        raise HTTPException(status_code=400, detail="La solicitud venció; inicia la conexión de nuevo") from None
    user = db.get(User, int(data["user_id"]))
    if user is None:
        raise HTTPException(status_code=400, detail="No se encontró el usuario que inició la conexión")
    flow = _flow(state)
    flow.fetch_token(code=code)
    save_account(db, user, flow.credentials)
    return RedirectResponse(f"{settings.frontend_url}/?gmail=connected")


@router.get("/messages", response_model=InboxResponse)
def messages(limit: int = Query(default=50, ge=1, le=100), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    try:
        return list_messages(db, user, limit)
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=502, detail="No se pudieron leer los correos de Gmail") from error


@router.get("/messages/{message_id}/attachments/{attachment_id}")
def attachment(message_id: str, attachment_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    content, filename, content_type = download_attachment(db, user, message_id, attachment_id)
    safe_preview_types = {"application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp"}
    disposition = "inline" if content_type in safe_preview_types else "attachment"
    return Response(content, media_type=content_type, headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(filename, safe='')}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })
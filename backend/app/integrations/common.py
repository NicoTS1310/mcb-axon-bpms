from cryptography.fernet import Fernet
from fastapi import HTTPException

from app.config import settings


def token_cipher() -> Fernet:
    if not settings.token_encryption_key:
        raise HTTPException(status_code=503, detail="Falta configurar TOKEN_ENCRYPTION_KEY")
    try:
        return Fernet(settings.token_encryption_key.encode())
    except (ValueError, TypeError):
        raise HTTPException(status_code=503, detail="TOKEN_ENCRYPTION_KEY no es una clave Fernet válida") from None


def categorize_message(subject: str, snippet: str, has_attachments: bool) -> str:
    text = f"{subject} {snippet}".casefold()
    if any(word in text for word in ("solicitud", "request", "cotización", "cotizacion", "trámite", "tramite")):
        return "solicitudes"
    if has_attachments or any(word in text for word in ("documento", "formulario", "7512", ".pdf")):
        return "documentos"
    return "general"
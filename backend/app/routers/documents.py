import hashlib
import os
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Document, User
from app.schemas import DocumentResponse
from app.security import get_current_user

router = APIRouter(prefix="/api/documents", tags=["documents"])
MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
ALLOWED_FILES = {
    ".pdf": ("application/pdf", lambda data: data.startswith(b"%PDF-")),
    ".png": ("image/png", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
    ".jpg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
    ".jpeg": ("image/jpeg", lambda data: data.startswith(b"\xff\xd8\xff")),
    ".webp": ("image/webp", lambda data: len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"),
}


@router.get("", response_model=list[DocumentResponse])
def list_documents(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.query(Document).filter_by(user_id=user.id).order_by(Document.created_at.desc()).all()


@router.post("", response_model=DocumentResponse, status_code=201)
async def upload_document(file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    extension = Path(filename).suffix.lower()
    file_type = ALLOWED_FILES.get(extension)
    if not filename or file_type is None:
        raise HTTPException(status_code=415, detail="Solo se admiten archivos PDF, PNG, JPG y WebP")

    storage_root = Path(settings.document_storage_path).resolve()
    user_dir = storage_root / str(user.id)
    user_dir.mkdir(parents=True, exist_ok=True)
    storage_key = f"{uuid.uuid4().hex}{extension}"
    destination = user_dir / storage_key
    temporary = user_dir / f".{storage_key}.tmp"
    digest = hashlib.sha256()
    size = 0
    header = b""
    try:
        with temporary.open("xb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_DOCUMENT_BYTES:
                    raise HTTPException(status_code=413, detail="El tamaño máximo por archivo es 25 MB")
                if len(header) < 16:
                    header += chunk[:16 - len(header)]
                digest.update(chunk)
                output.write(chunk)
        content_type, validate_signature = file_type
        if not validate_signature(header):
            raise HTTPException(status_code=415, detail="El contenido del archivo no coincide con su extensión")
        os.replace(temporary, destination)
        document = Document(user_id=user.id, filename=filename[:255], storage_key=f"{user.id}/{storage_key}",
                            content_type=content_type, size_bytes=size, sha256=digest.hexdigest())
        db.add(document)
        db.commit()
        db.refresh(document)
        return document
    except Exception:
        temporary.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        db.rollback()
        raise
    finally:
        await file.close()


@router.get("/{document_id}/file")
def download_document(document_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    document = db.query(Document).filter_by(id=document_id, user_id=user.id).first()
    if document is None:
        raise HTTPException(status_code=404, detail="No se encontró el documento")
    path = (Path(settings.document_storage_path).resolve() / document.storage_key).resolve()
    if not path.is_relative_to(Path(settings.document_storage_path).resolve()) or not path.is_file():
        raise HTTPException(status_code=404, detail="El archivo no está disponible en el almacenamiento local")
    disposition = "inline" if document.content_type in {"application/pdf", "image/png", "image/jpeg", "image/webp"} else "attachment"
    return FileResponse(path, media_type=document.content_type, filename=document.filename, content_disposition_type=disposition,
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})
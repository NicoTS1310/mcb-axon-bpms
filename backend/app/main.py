from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import Base, engine
from app.routers import auth, documents, gmail, outlook

Base.metadata.create_all(bind=engine)
app = FastAPI(title="AXON API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins, allow_credentials=True,
                   allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])
app.include_router(auth.router)
app.include_router(gmail.router)
app.include_router(outlook.router)
app.include_router(documents.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "axon-api"}


frontend_dir = Path(__file__).resolve().parents[2] / "dist"
if frontend_dir.is_dir():
    app.mount("/assets", StaticFiles(directory=frontend_dir / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        requested = frontend_dir / path
        if path and requested.is_file():
            return FileResponse(requested)
        return FileResponse(frontend_dir / "index.html")
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import CreateUserRequest, LoginRequest, UserResponse
from app.security import create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter_by(email=payload.email.lower()).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Correo o contraseña incorrectos")
    return {"access_token": create_access_token(user), "token_type": "bearer"}


@router.get("/me", response_model=UserResponse)
def current_user(user: User = Depends(get_current_user)):
    return user


@router.get("/users", response_model=list[UserResponse])
def list_users(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if user.role not in {"admin", "super_admin"}:
        raise HTTPException(status_code=403, detail="Solo un administrador puede gestionar usuarios")
    return db.query(User).order_by(User.email).all()


@router.post("/users", response_model=UserResponse, status_code=201)
def create_user(payload: CreateUserRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if user.role not in {"admin", "super_admin"}:
        raise HTTPException(status_code=403, detail="Solo un administrador puede gestionar usuarios")
    if payload.role == "admin" and user.role != "super_admin":
        raise HTTPException(status_code=403, detail="Solo el superadministrador puede crear administradores")
    email = payload.email.lower()
    if db.query(User).filter_by(email=email).first() is not None:
        raise HTTPException(status_code=409, detail="Ya existe un usuario con ese correo")
    new_user = User(email=email, password_hash=hash_password(payload.password), role=payload.role)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user
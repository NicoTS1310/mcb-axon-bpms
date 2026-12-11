from app.config import settings
from app.database import Base, SessionLocal, engine
from app.models import User
from app.security import hash_password


def main() -> None:
    email = settings.admin_email.strip().lower()
    password = settings.admin_password
    if not email or not password:
        raise SystemExit("Define ADMIN_EMAIL y ADMIN_PASSWORD antes de crear el usuario administrador.")
    if len(password) < 12 and not settings.allow_weak_admin_password:
        raise SystemExit("ADMIN_PASSWORD debe tener al menos 12 caracteres.")
    if len(password) < 12:
        print("Aviso: se permite una contraseña débil solo por ALLOW_WEAK_ADMIN_PASSWORD=true.")
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=email).first()
        if user is None:
            user = User(email=email, password_hash=hash_password(password), role="super_admin")
            db.add(user)
        else:
            user.password_hash, user.role = hash_password(password), "super_admin"
        db.commit()
    print(f"Administrador listo: {email}")


if __name__ == "__main__":
    main()
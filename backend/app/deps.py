from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)

#: A munkamenet-süti neve. HttpOnly, tehát JavaScript nem olvashatja ki.
SESSION_COOKIE = "kg_session"


def session_token(request: Request, credentials: HTTPAuthorizationCredentials | None) -> str | None:
    """A kéréshez tartozó token: Authorization fejléc, vagy HttpOnly süti.

    A fejlécet megtartjuk, mert a CLI/eszközök és a régi kliensek így hívnak; a
    böngésző viszont a sütit használja, ami XSS esetén sem olvasható ki.
    """
    if credentials and credentials.credentials:
        return credentials.credentials
    return request.cookies.get(SESSION_COOKIE)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    token = session_token(request, credentials)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bejelentkezés szükséges.",
        )
    email = decode_access_token(token)
    if not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Érvénytelen vagy lejárt munkamenet.",
        )
    user = db.query(User).filter(User.email == email, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Felhasználó nem található.",
        )
    return user

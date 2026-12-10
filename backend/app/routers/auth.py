from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app import audit, ratelimit
from app.database import get_db
from app.deps import SESSION_COOKIE, get_current_user
from app.models import User
from app.schemas import LoginRequest, TokenResponse
from app.security import ACCESS_TOKEN_EXPIRE_HOURS, create_access_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["Hitelesítés"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    ip = _client_ip(request)

    # Jelszó-próbálgatás lassítása: IP + e-mail páronként.
    key = ratelimit.key_for(ip, email)
    wait = ratelimit.retry_after(key)
    if wait > 0:
        audit.record(db, action="login_locked", actor=email, ip=ip, detail={"retry_after": wait})
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Túl sok hibás próbálkozás. Kérjük, próbálja újra később.",
            headers={"Retry-After": str(wait)},
        )

    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        ratelimit.register_failure(key)
        audit.record(db, action="login_failed", actor=email, ip=ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Hibás e-mail cím vagy jelszó.",
        )

    ratelimit.reset(key)
    token = create_access_token(subject=user.email)
    # A böngésző HttpOnly sütit kap: XSS-sel sem olvasható ki. A válaszban is ott
    # marad a token, mert a CLI és a régi kliensek Authorization fejléccel hívnak.
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=ACCESS_TOKEN_EXPIRE_HOURS * 3600,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )
    audit.record(db, action="login_success", actor=user.email, ip=ip)
    return TokenResponse(
        access_token=token,
        user_email=user.email,
        user_name=user.full_name,
    )


@router.post("/logout")
def logout(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.delete_cookie(SESSION_COOKIE, path="/")
    audit.record(db, action="logout", actor=current_user.email)
    return {"ok": True}


@router.get("/me")
def me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "email": current_user.email,
        "full_name": current_user.full_name,
    }

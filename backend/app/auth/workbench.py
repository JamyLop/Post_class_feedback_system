"""仅用于网站的工作台登录。后端持有 PKCE verifier，按已绑定的本地 ID 登录。"""
import base64
import hashlib
import secrets
import time
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token
from app.models.user import User
from app.schemas.auth import LoginResponse, UserOut
from app.services.family_access import record_family_access

router = APIRouter(prefix="/console")
CLIENT = "case"


class Callback(BaseModel):
    code: str = Field(min_length=1, max_length=1024)
    state: str = Field(min_length=1, max_length=128)


def _config():
    issuer, redirect = settings.workbench_issuer, settings.workbench_redirect
    source, target = urlsplit(issuer), urlsplit(redirect)
    local = (source.scheme == target.scheme == "http" and source.hostname == "127.0.0.1"
             and target.hostname == "localhost" and source.port and target.port)
    if (not (local or source.scheme == target.scheme == "https") or not source.hostname
            or not target.hostname or source.username is not None or target.username is not None
            or issuer != f"{source.scheme}://{source.netloc}" or target.fragment):
        raise HTTPException(404, "未启用控制台登录")
    return issuer, redirect, "case_oidc" if local else "__Host-case_oidc", not local


def _hash(value: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(value.encode()).digest()).rstrip(b"=").decode()


@router.post("/start")
def start(response: Response):
    issuer, redirect, cookie, secure = _config()
    verifier = secrets.token_urlsafe(32)
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(cookie, verifier, max_age=300, secure=secure, httponly=True, samesite="lax")
    params = urlencode(dict(client_id=CLIENT, redirect_uri=redirect, response_type="code",
                            scope="openid", state=_hash("state:" + verifier),
                            nonce=_hash("nonce:" + verifier), code_challenge=_hash(verifier),
                            code_challenge_method="S256"))
    return {"url": f"{issuer}/auth?{params}"}


def _resolve(issuer: str, redirect: str, code: str, verifier: str) -> int:
    with httpx.Client(timeout=6, trust_env=False) as client:
        reply = client.post(issuer + "/token", data=dict(grant_type="authorization_code",
                            code=code, client_id=CLIENT, redirect_uri=redirect, code_verifier=verifier))
        token = reply.raise_for_status().json()["id_token"]
        kid = jwt.get_unverified_header(token)["kid"]
        keys = client.get(issuer + "/jwks").raise_for_status().json()["keys"]
        key, = [k for k in keys if k["kid"] == kid and k["kty"] == "RSA"]
    claims = jwt.decode(token, jwt.PyJWK.from_dict(key, algorithm="RS256").key, algorithms=["RS256"],
                        issuer=issuer, audience=CLIENT,
                        options={"require": ["exp", "iat", "nonce", "sub", "iss", "aud"], "strict_aud": True})
    if (claims["nonce"] != _hash("nonce:" + verifier) or claims.get("azp", CLIENT) != CLIENT
            or int(claims["iat"]) < time.time() - 300):
        raise ValueError()
    pairs = (pair.strip().split("=", 1) for pair in settings.workbench_bindings.split(",") if pair.strip())
    local, = [int(value) for sub, value in pairs if sub == claims["sub"]]
    return local


@router.post("/callback", response_model=LoginResponse)
def callback(body: Callback, request: Request, response: Response, db: Session = Depends(get_db)):
    issuer, redirect, cookie, secure = _config()
    verifier = request.cookies.get(cookie)
    denied = HTTPException(403, "控制台登录失败，请核对账号绑定和权限")
    if not verifier or _hash("state:" + verifier) != body.state:
        raise denied
    try:
        local = _resolve(issuer, redirect, body.code, verifier)
    except (httpx.HTTPError, jwt.PyJWTError, ValueError, TypeError, KeyError, OverflowError):
        raise denied from None
    user = db.get(User, local)
    if user is None or user.status != "active":
        raise denied
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(cookie, secure=secure, httponly=True)
    record_family_access(db, user, "login", "工作台登录")
    return LoginResponse(access_token=create_access_token(user.id, user.role), user=UserOut.model_validate(user))

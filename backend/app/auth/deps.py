"""认证依赖：解析 JWT 获取当前用户、角色校验。"""

from typing import List

import jwt
from fastapi import Request, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.user import ROLE_DORM, User

bearer_scheme = HTTPBearer(auto_error=False)

UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="未登录或凭证无效",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """解析 Bearer Token → 加载用户；未登录/无效/被禁用均抛 401。"""
    if credentials is None:
        raise UNAUTHORIZED
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError:
        raise UNAUTHORIZED
    user_id = payload.get("sub")
    if not user_id:
        raise UNAUTHORIZED
    user = db.get(User, int(user_id))
    if user is None or user.status != "active":
        raise UNAUTHORIZED
    # 旧接口中有只要求登录的读操作，宿管身份仅开放自身账号与住宿模块。
    if user.role == ROLE_DORM and request.scope['endpoint'].__module__ not in (
        'app.auth.router', 'app.api.dormitory',
    ):
        raise HTTPException(403, '无权限访问')
    return user


def require_roles(roles: List[str]):
    """返回依赖函数：仅允许指定角色访问，否则 403。"""
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="无权限访问"
            )
        return user

    return checker

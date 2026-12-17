from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request

from ..db import get_db
from ..models import User
from ..settings import SECRET


def make_token(user):
    return jwt.encode({"sub": str(user.id), "exp": datetime.now(timezone.utc) + timedelta(hours=12)}, SECRET, algorithm="HS256")


def current_user(request: Request, db=Depends(get_db)) -> User:
    raw = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    try:
        user = db.get(User, int(jwt.decode(raw, SECRET, algorithms=["HS256"])["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError):
        user = None
    if not user:
        raise HTTPException(401, "Please sign in again.")
    return user


def role(*allowed):
    def check(user: User = Depends(current_user)):
        if user.role not in allowed:
            raise HTTPException(403, f"This action needs the {' or '.join(allowed)} role.")
        return user
    return check

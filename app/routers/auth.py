from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.db import get_session
from app.schemas.auth import Credentials, Token, UserOut
from app.services import user_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Email already registered"}},
)
async def register(data: Credentials, session: AsyncSession = Depends(get_session)) -> UserOut:
    try:
        user = await user_service.register(session, data.email, data.password)
    except user_service.EmailTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered") from None
    return UserOut(id=user.id, email=user.email)


@router.post("/login", response_model=Token, responses={401: {"description": "Bad credentials"}})
async def login(data: Credentials, session: AsyncSession = Depends(get_session)) -> Token:
    user = await user_service.authenticate(session, data.email, data.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return Token(access_token=create_access_token(user.id))

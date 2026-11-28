from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.security import OAuth2PasswordRequestForm

from app.auth import service
from app.auth.schemas import LoginRequest, RefreshRequest, RegisterRequest, TokenPair
from app.core.config import get_settings
from app.core.dependencies import DBSession
from app.core.rate_limit import limiter
from app.users.schemas import UserOut

router = APIRouter(prefix="/auth", tags=["Auth"])
_AUTH_LIMIT = get_settings().AUTH_RATE_LIMIT


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(_AUTH_LIMIT)
async def register(request: Request, payload: RegisterRequest, db: DBSession) -> UserOut:
    user = await service.register_user(db, payload, request)
    return UserOut.model_validate(user)


@router.post("/login", response_model=TokenPair)
@limiter.limit(_AUTH_LIMIT)
async def login(request: Request, payload: LoginRequest, db: DBSession) -> TokenPair:
    user = await service.authenticate(db, payload.email, payload.password, request)
    return service.issue_tokens(user)


@router.post("/token", response_model=TokenPair, include_in_schema=True,
             summary="OAuth2 password flow (used by the Swagger 'Authorize' button)")
@limiter.limit(_AUTH_LIMIT)
async def token(
    request: Request, form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DBSession
) -> TokenPair:
    user = await service.authenticate(db, form.username.strip().lower(), form.password, request)
    return service.issue_tokens(user)


@router.post("/refresh", response_model=TokenPair)
@limiter.limit(_AUTH_LIMIT)
async def refresh(request: Request, payload: RefreshRequest, db: DBSession) -> TokenPair:
    return await service.refresh_tokens(db, payload.refresh_token)

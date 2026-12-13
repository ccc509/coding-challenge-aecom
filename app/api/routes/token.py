from fastapi import APIRouter, HTTPException

from app.api import openapi
from app.api.schemas.token import TokenOut, TokenRequest
from app.auth.authenticate import authenticate
from app.auth.tokens import create_access_token
from app.config import get_settings

router = APIRouter(prefix="/token", tags=["auth"])


@router.post(
    "",
    response_model=TokenOut,
    summary="Get a bearer token",
    description=(
        "Exchange the admin username and password for a token that expires after "
        "`expires_in` seconds. Send it as `Authorization: Bearer <access_token>`."
    ),
    responses={
        401: {"model": openapi.ErrorOut, "description": "Wrong username or password."},
        **openapi.UNPROCESSABLE,
    },
)
def issue_token(body: TokenRequest) -> TokenOut:
    settings = get_settings()
    if not authenticate(body.username, body.password):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    access_token = create_access_token(
        body.username,
        secret=settings.jwt_secret,
        ttl_seconds=settings.access_token_ttl_seconds,
    )
    return TokenOut(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.access_token_ttl_seconds,
    )

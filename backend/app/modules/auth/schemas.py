from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

RoleName = Literal["Admin", "Editor", "Operator", "Viewer"]
UserStatus = Literal["active", "disabled"]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class UserView(BaseModel):
    id: str
    username: str
    display_name: str
    email: str | None
    status: UserStatus
    roles: list[str]
    permissions: list[str]
    has_password: bool
    is_oidc: bool
    last_login_at: datetime | None


class AuthMe(BaseModel):
    user: UserView
    csrf_token: str
    auth_method: str
    token_scopes: list[str] | None = None


class LoginResult(BaseModel):
    user: UserView
    csrf_token: str
    auth_method: str
    expires_at: datetime


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=256)
    role: RoleName


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: RoleName | None = None
    status: UserStatus | None = None
    password: str | None = Field(default=None, min_length=1, max_length=256)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


ApiTokenStatus = Literal["active", "expired", "revoked"]


class ApiTokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str] = Field(min_length=1, max_length=20)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)
    user_id: str | None = Field(default=None, max_length=36)


class ApiTokenView(BaseModel):
    id: str
    user_id: str
    username: str
    name: str
    token_prefix: str
    scopes: list[str]
    status: ApiTokenStatus
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None
    created_by: str | None
    created_by_username: str | None
    created_at: datetime
    updated_at: datetime


class ApiTokenCreated(ApiTokenView):
    token: str
    warning: str = "复制并妥善保存此令牌；它只会在创建时显示一次。"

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

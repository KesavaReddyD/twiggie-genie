"""Pydantic request and response schemas shared by REST and MCP (SPEC-02+)."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.models import Diet


class ProfileOut(BaseModel):
    diet: Diet
    allergens: list[str]
    budget: int
    city: str
    address_line: str
    lat: float
    lng: float


class ProfileUpdate(BaseModel):
    diet: Diet | None = None
    allergens: list[str] | None = None
    budget: int | None = Field(default=None, gt=0)
    city: str | None = None
    address_line: str | None = Field(default=None, min_length=1, max_length=250)
    lat: float | None = None
    lng: float | None = None


class MeOut(BaseModel):
    id: uuid.UUID
    email: str | None
    name: str
    profile: ProfileOut


class SignupRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    city: str
    address_line: str | None = Field(default=None, max_length=250)
    diet: Diet = Diet.VEG
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, gt=0)


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class AuthResponse(BaseModel):
    token: str
    user: MeOut


class TokenResponse(BaseModel):
    token: str


class EvalTokenRequest(BaseModel):
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = Field(default=500, gt=0)

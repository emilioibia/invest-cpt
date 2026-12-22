from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=32)
    accepted_risk_terms: bool = True


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    user_id: str


class VaultSecretSaveRequest(BaseModel):
    secret_type: Literal["binance_api_key", "binance_api_secret", "gemini_api_key"]
    secret_value: str = Field(min_length=8, max_length=512)


class VaultSecretOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    secret_type: str
    masked_preview: str
    is_valid: bool
    permissions: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime


class UserPreferencesUpdate(BaseModel):
    llm_mode: Literal["platform_credits", "byok_gemini"] | None = None
    trading_mode: Literal["paper", "testnet", "live"] | None = None
    bnb_fee_enabled: bool | None = None
    basket_count: int | None = Field(default=None, ge=1, le=20)
    onboarding_step: Literal["welcome", "binance_account", "binance_api", "llm_choice", "ready"] | None = None


class SubscriptionSummary(BaseModel):
    id: str
    plan_slug: str
    plan_name: str
    price_brl: Decimal
    status: str
    payment_status: str
    card_brand: str | None = None
    card_last4: str | None = None
    current_period_end: datetime | None = None


class UserProfileOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    is_active: bool
    phone: str | None = None
    onboarding_step: str
    llm_mode: str
    trading_mode: str
    order_authorized: bool
    bnb_fee_enabled: bool
    basket_count: int
    llm_credit_balance_brl: Decimal
    vault_secrets: list[VaultSecretOut]
    subscription: SubscriptionSummary | None = None
    created_at: datetime


class PlanOut(BaseModel):
    id: str
    slug: str
    name: str
    description: str
    price_brl: Decimal
    initial_llm_credit_brl: Decimal
    max_baskets: int
    features: list[str]
    is_active: bool


class SubscribeCardRequest(BaseModel):
    plan_slug: str
    card_number: str = Field(min_length=13, max_length=19)
    card_holder_name: str = Field(min_length=2, max_length=120)
    expiration_month: int = Field(ge=1, le=12)
    expiration_year: int = Field(ge=2025, le=2045)
    security_code: str = Field(min_length=3, max_length=4)
    payer_doc_number: str | None = Field(default=None, max_length=20)


class LlmTopupRequest(BaseModel):
    amount_brl: Decimal = Field(ge=Decimal("10.00"), le=Decimal("5000.00"))
    card_number: str = Field(min_length=13, max_length=19)
    card_holder_name: str = Field(min_length=2, max_length=120)
    expiration_month: int = Field(ge=1, le=12)
    expiration_year: int = Field(ge=2025, le=2045)
    security_code: str = Field(min_length=3, max_length=4)


class SupportTicketCreate(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    message: str = Field(min_length=2, max_length=4000)
    priority: Literal["normal", "high", "urgent"] = "normal"


class SupportMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class SupportTicketStatusUpdate(BaseModel):
    status: Literal["open", "in_progress", "resolved", "closed"]

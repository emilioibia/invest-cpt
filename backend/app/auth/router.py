from datetime import timedelta, timezone
from decimal import Decimal
import hashlib
import json
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import mailer
from app.core.audit import record_audit
from app.core.bootstrap import init_paper_balances
from app.core.deps import get_current_user
from app.core.security import create_access_token, hash_password, verify_password
from app.core.vault import delete_user_secret, list_user_secrets_metadata, store_user_secret
from app.database import get_db
from app.models import LlmCreditLedger, PasswordResetToken, Plan, Subscription, User, utcnow
from app.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SubscriptionSummary,
    TokenResponse,
    UserPreferencesUpdate,
    UserProfileOut,
    VaultSecretOut,
    VaultSecretSaveRequest,
)

router = APIRouter(tags=["auth-vault"])


def get_llm_balance(db: Session, user_id: str) -> Decimal:
    total = (
        db.query(func.coalesce(func.sum(LlmCreditLedger.amount_brl), 0))
        .filter(LlmCreditLedger.user_id == user_id)
        .scalar()
    )
    return Decimal(str(total)).quantize(Decimal("0.0001"))


def build_user_profile(db: Session, user: User) -> UserProfileOut:
    secrets_meta = [VaultSecretOut(**item) for item in list_user_secrets_metadata(db, user.id)]
    latest_sub = (
        db.query(Subscription)
        .filter(Subscription.user_id == user.id)
        .order_by(Subscription.created_at.desc())
        .first()
    )
    sub_summary = None
    if latest_sub:
        plan = db.query(Plan).filter(Plan.id == latest_sub.plan_id).first()
        if plan:
            sub_summary = SubscriptionSummary(
                id=latest_sub.id,
                plan_slug=plan.slug,
                plan_name=plan.name,
                price_brl=plan.price_brl,
                status=latest_sub.status,
                payment_status=latest_sub.payment_status,
                card_brand=latest_sub.card_brand,
                card_last4=latest_sub.card_last4,
                current_period_end=latest_sub.current_period_end,
            )

    return UserProfileOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        phone=user.phone,
        onboarding_step=user.onboarding_step,
        llm_mode=user.llm_mode,
        trading_mode=user.trading_mode,
        order_authorized=user.order_authorized,
        bnb_fee_enabled=user.bnb_fee_enabled,
        basket_count=user.basket_count,
        llm_credit_balance_brl=get_llm_balance(db, user.id),
        vault_secrets=secrets_meta,
        subscription=sub_summary,
        created_at=user.created_at,
    )


@router.post("/api/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Este e-mail já está cadastrado.")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        phone=payload.phone,
        role="client",
        onboarding_step="welcome",
        llm_mode="platform_credits",
        trading_mode="paper",
        order_authorized=False,  # Always human-in-the-loop
        accepted_risk_terms_at=utcnow() if payload.accepted_risk_terms else None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # Seed Paper Trading virtual wallet (1000 USDT + 0.25 BNB)
    init_paper_balances(db, user.id)

    record_audit(
        db,
        action="user.register",
        resource_type="user",
        user_id=user.id,
        actor_role="client",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
        metadata={"email": email},
    )

    token = create_access_token(user.id, user.role)
    return TokenResponse(access_token=token, role=user.role, user_id=user.id)


@router.post("/api/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="E-mail ou senha inválidos.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Conta suspensa. Contate o suporte.")

    record_audit(
        db,
        action="user.login",
        resource_type="user",
        user_id=user.id,
        actor_role=user.role,
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )

    token = create_access_token(user.id, user.role)
    return TokenResponse(access_token=token, role=user.role, user_id=user.id)


def _hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


@router.post("/api/auth/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Request a password reset email (always returns generic 200 to prevent enumeration)."""
    generic_response = {
        "message": (
            "Se este e-mail estiver cadastrado, enviaremos um link para redefinir sua senha "
            "em instantes. Verifique também sua caixa de spam."
        )
    }

    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not user.is_active:
        return generic_response

    now = utcnow()
    window_start = now - timedelta(minutes=15)
    recent_count = (
        db.query(func.count(PasswordResetToken.id))
        .filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.created_at >= window_start,
        )
        .scalar()
        or 0
    )
    if recent_count >= 3:
        return generic_response

    # Invalidate prior unused tokens for this user
    prior_unused = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .all()
    )
    for row in prior_unused:
        row.used_at = now

    settings = get_settings()
    ttl_minutes = max(5, min(int(settings.password_reset_ttl_minutes or 30), 120))
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_reset_token(raw_token)
    ip_address = request.client.host if request.client else None

    reset_row = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=now + timedelta(minutes=ttl_minutes),
        requested_ip=ip_address,
    )
    db.add(reset_row)
    db.commit()

    base_url = (settings.frontend_url or "https://bclean.ia.br").strip().rstrip("/")
    reset_url = f"{base_url}/auth?mode=reset&token={raw_token}"
    delivered = mailer.send_password_reset_email(
        to_email=user.email,
        full_name=user.full_name,
        reset_url=reset_url,
        ttl_minutes=ttl_minutes,
    )

    record_audit(
        db,
        action="auth.password_reset_requested",
        resource_type="user",
        user_id=user.id,
        actor_role=user.role,
        resource_id=user.id,
        ip_address=ip_address,
        metadata={"delivered": delivered, "ttl_minutes": ttl_minutes},
    )

    return generic_response


@router.post("/api/auth/reset-password")
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Consume a single-use password reset token and update the user's password."""
    token_hash = _hash_reset_token(payload.token)
    reset_row = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == token_hash)
        .first()
    )

    now = utcnow()
    if reset_row is None or reset_row.used_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Link de recuperação inválido ou já utilizado. Solicite um novo link.",
        )

    expires_at = reset_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Este link de recuperação expirou. Solicite um novo link.",
        )

    user = db.query(User).filter(User.id == reset_row.user_id).first()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conta não encontrada ou inativa.",
        )

    user.password_hash = hash_password(payload.new_password)
    reset_row.used_at = now

    # Mark any other unused tokens for this user as used
    other_unused = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.id != reset_row.id,
        )
        .all()
    )
    for row in other_unused:
        row.used_at = now

    db.commit()

    record_audit(
        db,
        action="auth.password_reset_completed",
        resource_type="user",
        user_id=user.id,
        actor_role=user.role,
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )

    return {"message": "Senha redefinida com sucesso! Você já pode entrar com sua nova senha."}


@router.get("/api/auth/me", response_model=UserProfileOut)
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return build_user_profile(db, current_user)


@router.patch("/api/auth/preferences", response_model=UserProfileOut)
def update_preferences(
    payload: UserPreferencesUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    changes = payload.model_dump(exclude_none=True)
    for key, value in changes.items():
        setattr(current_user, key, value)
    db.commit()
    db.refresh(current_user)

    record_audit(
        db,
        action="user.preferences_updated",
        resource_type="user",
        user_id=current_user.id,
        actor_role=current_user.role,
        resource_id=current_user.id,
        ip_address=request.client.host if request.client else None,
        metadata=changes,
    )
    return build_user_profile(db, current_user)


@router.get("/api/vault/secrets", response_model=list[VaultSecretOut])
def list_vault_secrets(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [VaultSecretOut(**item) for item in list_user_secrets_metadata(db, current_user.id)]


def _audit_binance_key_permissions(
    api_key: str,
    api_secret: str,
    trading_mode: str,
) -> dict | None:
    """When operating in live/testnet mode, actively audit Binance API key restrictions.

    Raises HTTP 400 if ``enableWithdrawals`` is enabled on the key.
    """
    if trading_mode not in ("live", "testnet"):
        return None
    from app.trading.binance_client import BinanceAPIError, BinanceSpotClient

    client = BinanceSpotClient(api_key=api_key, api_secret=api_secret, mode=trading_mode)
    try:
        perms = client.check_api_permissions()
    except BinanceAPIError:
        # Network/geo restriction or testnet without sapi/apiRestrictions: allow save as unverified
        return {"verified_live": False, "spot_trading": True, "withdraw_blocked": True}

    if perms.get("enable_withdrawals"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Chave rejeitada por segurança: a permissão de SAQUE (Enable Withdrawals) está ativa "
                "nesta API Key da Binance. Desative saques no portal da Binance e tente novamente."
            ),
        )
    return {
        "verified_live": True,
        "spot_trading": bool(perms.get("spot_trading_enabled", True)),
        "withdraw_blocked": True,
        "ip_restrict": bool(perms.get("ip_restrict", False)),
    }


@router.post("/api/vault/secrets", response_model=VaultSecretOut, status_code=status.HTTP_201_CREATED)
def save_vault_secret(
    payload: VaultSecretSaveRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.core.vault import get_user_secret

    permissions: dict = {}
    if payload.secret_type in ("binance_api_key", "binance_api_secret"):
        permissions = {"spot_trading": True, "withdraw_blocked": True, "verified_live": False}
        # If both key and secret will be available, actively validate Binance restrictions in live/testnet
        candidate_key = (
            payload.secret_value.strip()
            if payload.secret_type == "binance_api_key"
            else get_user_secret(db, current_user.id, "binance_api_key")
        )
        candidate_secret = (
            payload.secret_value.strip()
            if payload.secret_type == "binance_api_secret"
            else get_user_secret(db, current_user.id, "binance_api_secret")
        )
        if candidate_key and candidate_secret:
            try:
                audited = _audit_binance_key_permissions(
                    candidate_key, candidate_secret, current_user.trading_mode
                )
            except HTTPException:
                record_audit(
                    db,
                    action="vault.binance_withdrawals_blocked",
                    resource_type="vault_secret",
                    user_id=current_user.id,
                    actor_role=current_user.role,
                    resource_id=payload.secret_type,
                    ip_address=request.client.host if request.client else None,
                    metadata={"reason": "enableWithdrawals=True"},
                )
                raise
            if audited:
                permissions = audited
    elif payload.secret_type == "gemini_api_key":
        permissions = {"provider": "google_ai_studio"}
        # Automatically switch preference if user configures their own Gemini key
        if current_user.onboarding_step in ("llm_choice", "binance_api"):
            current_user.onboarding_step = "ready"

    record = store_user_secret(
        db=db,
        user_id=current_user.id,
        secret_type=payload.secret_type,
        plaintext=payload.secret_value,
        permissions=permissions,
        is_valid=True,
    )

    # Advance onboarding step automatically when Binance keys are stored
    stored_types = {item["secret_type"] for item in list_user_secrets_metadata(db, current_user.id)}
    if {"binance_api_key", "binance_api_secret"}.issubset(stored_types):
        if current_user.onboarding_step in ("welcome", "binance_account", "binance_api"):
            current_user.onboarding_step = "llm_choice"
            db.commit()

    record_audit(
        db,
        action="vault.secret_saved",
        resource_type="vault_secret",
        user_id=current_user.id,
        actor_role=current_user.role,
        resource_id=payload.secret_type,
        ip_address=request.client.host if request.client else None,
        metadata={
            "secret_type": payload.secret_type,
            "masked_preview": record.masked_preview,
            "verified_live": permissions.get("verified_live", False),
        },
    )

    return VaultSecretOut(
        secret_type=record.secret_type,
        masked_preview=record.masked_preview,
        is_valid=record.is_valid,
        permissions=json.loads(record.permissions_json or "{}"),
        updated_at=record.updated_at,
    )


@router.delete("/api/vault/secrets/{secret_type}")
def remove_vault_secret(
    secret_type: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    deleted = delete_user_secret(db, current_user.id, secret_type)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Credencial não encontrada no cofre.")
    record_audit(
        db,
        action="vault.secret_deleted",
        resource_type="vault_secret",
        user_id=current_user.id,
        actor_role=current_user.role,
        resource_id=secret_type,
        ip_address=request.client.host if request.client else None,
    )
    return {"deleted": True, "secret_type": secret_type}

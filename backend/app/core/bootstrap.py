"""Bootstrap default subscription plans and initial admin account."""

from decimal import Decimal
import json

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.security import hash_password
from app.models import PaperBalance, Plan, User

DEFAULT_PLANS = [
    {
        "slug": "clean_start",
        "name": "Clean Start",
        "description": "Ideal para começar com disciplina 2:1, educação guiada por IA e até 4 cestas simultâneas.",
        "price_brl": Decimal("79.00"),
        "initial_llm_credit_brl": Decimal("39.50"),  # 50% do valor do plano
        "max_baskets": 4,
        "features": [
            "R$ 39,50 em créditos de IA inclusos no 1º cadastro (50%)",
            "Scanner técnico com 5 filtros em tempo real na Binance Spot",
            "Até 4 cestas independentes com trava OCO (+10% / -5%)",
            "Modo Simulador (Paper Trading) ilimitado",
            "Opção BYOK (usar sua própria API Key Gemini sem custo extra)",
            "Suporte integrado na plataforma",
        ],
    },
    {
        "slug": "clean_pro",
        "name": "Clean Pro",
        "description": "Para investidores ativos que querem diversificar em até 8 cestas com giro composto e voz.",
        "price_brl": Decimal("149.00"),
        "initial_llm_credit_brl": Decimal("74.50"),  # 50% do valor do plano
        "max_baskets": 8,
        "features": [
            "R$ 74,50 em créditos de IA inclusos no 1º cadastro (50%)",
            "Até 8 cestas independentes com OCO 24/7 na Binance",
            "Conversão assistida de poeira para BNB (taxa reduzida)",
            "Interação completa por texto e voz + tutor didático",
            "Opção BYOK (Gemini próprio) ou recarga sob demanda",
            "Suporte prioritário",
        ],
    },
    {
        "slug": "clean_scale",
        "name": "Clean Scale",
        "description": "Máxima diversificação em até 15 cestas, auditoria completa e atendimento dedicado.",
        "price_brl": Decimal("299.00"),
        "initial_llm_credit_brl": Decimal("149.50"),  # 50% do valor do plano
        "max_baskets": 15,
        "features": [
            "R$ 149,50 em créditos de IA inclusos no 1º cadastro (50%)",
            "Até 15 cestas independentes com juros compostos",
            "Auditoria detalhada de ordens e relatórios de performance",
            "Gestão completa de taxas BNB + venda rápida para USDT",
            "Opção BYOK (Gemini próprio) ou recarga sob demanda",
            "Suporte dedicado com SLA prioritário",
        ],
    },
]


def seed_plans(db: Session) -> None:
    for item in DEFAULT_PLANS:
        existing = db.query(Plan).filter(Plan.slug == item["slug"]).first()
        if not existing:
            db.add(
                Plan(
                    slug=item["slug"],
                    name=item["name"],
                    description=item["description"],
                    price_brl=item["price_brl"],
                    initial_llm_credit_brl=item["initial_llm_credit_brl"],
                    max_baskets=item["max_baskets"],
                    features_json=json.dumps(item["features"], ensure_ascii=False),
                    is_active=True,
                )
            )
    db.commit()


def ensure_admin_user(db: Session) -> User:
    settings = get_settings()
    admin = db.query(User).filter(User.email == settings.admin_bootstrap_email).first()
    if not admin:
        admin = User(
            email=settings.admin_bootstrap_email,
            full_name="Administrador Clean B",
            password_hash=hash_password(settings.admin_bootstrap_password),
            role="admin",
            is_active=True,
            onboarding_step="ready",
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
    return admin


def init_paper_balances(db: Session, user_id: str) -> None:
    defaults = [
        ("USDT", Decimal("1000.00000000")),
        ("BNB", Decimal("0.25000000")),
    ]
    for asset, amount in defaults:
        existing = (
            db.query(PaperBalance)
            .filter(PaperBalance.user_id == user_id, PaperBalance.asset == asset)
            .first()
        )
        if not existing:
            db.add(PaperBalance(user_id=user_id, asset=asset, free=amount, locked=Decimal("0")))
    db.commit()


def bootstrap_all(db: Session) -> None:
    seed_plans(db)
    ensure_admin_user(db)

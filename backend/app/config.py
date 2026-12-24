from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Bclean Invest"
    app_env: str = "development"
    database_url: str = "sqlite:///./clean_b_invest.db"

    secret_key: str = "dev-jwt-secret-change-in-production-32bytes-minimum"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7  # 7 days

    vault_master_key: str = "dev-vault-master-key-change-in-production-32bytes-min"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    binance_base_url: str = "https://api.binance.com"
    binance_testnet_url: str = "https://testnet.binance.vision"

    mercado_pago_access_token: str = ""
    mercado_pago_public_key: str = ""
    mercado_pago_webhook_secret: str = "dev-mp-webhook-secret"
    allow_sandbox_payments: bool = True

    admin_bootstrap_email: str = "admin@cleanbinvest.com"
    admin_bootstrap_password: str = "CleanAdmin!2026"

    # Transactional email (Resend HTTP API or SMTP for password recovery)
    resend_api_key: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_from_email: str = "no-reply@bclean.ia.br"
    smtp_from_name: str = "Bclean Invest"
    password_reset_ttl_minutes: int = 30

    frontend_url: str = "http://localhost:3000"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://admin.localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

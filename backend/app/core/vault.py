"""Multi-tenant authenticated encryption vault using HKDF-SHA256 + AES-256-GCM.

Each secret is encrypted with a tenant- and secret-type-specific derived key
and bound via Associated Authenticated Data (AAD) to (user_id, secret_type, key_version).
Ciphertext copied from one tenant to another cannot be decrypted.
"""

import base64
import json
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import VaultSecret

KEY_VERSION = 1


def _derive_tenant_key(user_id: str, secret_type: str, key_version: int = KEY_VERSION) -> bytes:
    settings = get_settings()
    master = settings.vault_master_key.encode("utf-8")
    info = f"clean-b-invest:vault:v{key_version}:{user_id}:{secret_type}".encode("utf-8")
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"clean-b-invest-vault-salt-v1",
        info=info,
    )
    return hkdf.derive(master)


def _build_aad(user_id: str, secret_type: str, key_version: int = KEY_VERSION) -> bytes:
    return f"{user_id}:{secret_type}:v{key_version}".encode("utf-8")


def mask_secret(value: str) -> str:
    clean = value.strip()
    if len(clean) <= 8:
        return "••••" + clean[-2:] if len(clean) >= 2 else "••••"
    return f"{clean[:4]}••••{clean[-4:]}"


def encrypt_secret(user_id: str, secret_type: str, plaintext: str) -> tuple[str, str]:
    key = _derive_tenant_key(user_id, secret_type, KEY_VERSION)
    nonce = os.urandom(12)
    aad = _build_aad(user_id, secret_type, KEY_VERSION)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), aad)
    return (
        base64.b64encode(ciphertext).decode("ascii"),
        base64.b64encode(nonce).decode("ascii"),
    )


def decrypt_secret(
    user_id: str,
    secret_type: str,
    ciphertext_b64: str,
    nonce_b64: str,
    key_version: int = KEY_VERSION,
) -> str:
    key = _derive_tenant_key(user_id, secret_type, key_version)
    aad = _build_aad(user_id, secret_type, key_version)
    ciphertext = base64.b64decode(ciphertext_b64.encode("ascii"))
    nonce = base64.b64decode(nonce_b64.encode("ascii"))
    plaintext_bytes = AESGCM(key).decrypt(nonce, ciphertext, aad)
    return plaintext_bytes.decode("utf-8")


def store_user_secret(
    db: Session,
    user_id: str,
    secret_type: str,
    plaintext: str,
    permissions: dict | None = None,
    is_valid: bool = True,
) -> VaultSecret:
    cleaned = plaintext.strip()
    ciphertext_b64, nonce_b64 = encrypt_secret(user_id, secret_type, cleaned)
    preview = mask_secret(cleaned)
    perms_str = json.dumps(permissions or {})

    record = (
        db.query(VaultSecret)
        .filter(VaultSecret.user_id == user_id, VaultSecret.secret_type == secret_type)
        .first()
    )
    if record:
        record.ciphertext_b64 = ciphertext_b64
        record.nonce_b64 = nonce_b64
        record.key_version = KEY_VERSION
        record.masked_preview = preview
        record.permissions_json = perms_str
        record.is_valid = is_valid
    else:
        record = VaultSecret(
            user_id=user_id,
            secret_type=secret_type,
            ciphertext_b64=ciphertext_b64,
            nonce_b64=nonce_b64,
            key_version=KEY_VERSION,
            masked_preview=preview,
            permissions_json=perms_str,
            is_valid=is_valid,
        )
        db.add(record)
    db.commit()
    db.refresh(record)
    return record


def get_user_secret(db: Session, user_id: str, secret_type: str) -> str | None:
    record = (
        db.query(VaultSecret)
        .filter(VaultSecret.user_id == user_id, VaultSecret.secret_type == secret_type)
        .first()
    )
    if not record:
        return None
    return decrypt_secret(
        user_id=user_id,
        secret_type=secret_type,
        ciphertext_b64=record.ciphertext_b64,
        nonce_b64=record.nonce_b64,
        key_version=record.key_version,
    )


def list_user_secrets_metadata(db: Session, user_id: str) -> list[dict]:
    rows = (
        db.query(VaultSecret)
        .filter(VaultSecret.user_id == user_id)
        .order_by(VaultSecret.secret_type.asc())
        .all()
    )
    return [
        {
            "secret_type": row.secret_type,
            "masked_preview": row.masked_preview,
            "is_valid": row.is_valid,
            "permissions": json.loads(row.permissions_json or "{}"),
            "updated_at": row.updated_at,
        }
        for row in rows
    ]


def delete_user_secret(db: Session, user_id: str, secret_type: str) -> bool:
    record = (
        db.query(VaultSecret)
        .filter(VaultSecret.user_id == user_id, VaultSecret.secret_type == secret_type)
        .first()
    )
    if not record:
        return False
    db.delete(record)
    db.commit()
    return True

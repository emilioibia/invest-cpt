"""Transactional email delivery for Bclean Invest (Resend HTTP API or SMTP)."""

from email.message import EmailMessage
import html
import logging
import smtplib
import ssl

import httpx

from app.config import get_settings

logger = logging.getLogger("bclean.mailer")


def is_email_configured() -> bool:
    """Return True if either Resend API or SMTP credentials are configured."""
    settings = get_settings()
    if (settings.resend_api_key or "").strip():
        return True
    if (settings.smtp_host or "").strip() and (settings.smtp_from_email or "").strip():
        return True
    return False


def _build_reset_email_bodies(full_name: str, reset_url: str, ttl_minutes: int) -> tuple[str, str]:
    first_name = (full_name or "Investidor").strip().split()[0]
    safe_name = html.escape(first_name)
    safe_url = html.escape(reset_url, quote=True)

    text_body = (
        f"Olá, {first_name}!\n\n"
        f"Recebemos uma solicitação para redefinir a senha da sua conta na Bclean Invest.\n\n"
        f"Acesse o link abaixo para criar uma nova senha (válido por {ttl_minutes} minutos):\n"
        f"{reset_url}\n\n"
        f"Se você não fez esta solicitação, pode ignorar este e-mail com segurança — "
        f"sua senha atual continua protegida.\n\n"
        f"— Equipe Bclean Invest"
    )

    html_body = f"""<!DOCTYPE html>
<html lang="pt-BR">
  <body style="margin:0;padding:0;background-color:#010409;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#F0F6FC;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:32px 16px;background-color:#010409;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;background-color:#0D1117;border:1px solid #30363D;border-radius:14px;overflow:hidden;">
            <tr>
              <td style="height:3px;background:linear-gradient(90deg,#238636,#58A6FF);"></td>
            </tr>
            <tr>
              <td style="padding:28px 28px 24px;">
                <div style="font-size:18px;font-weight:700;letter-spacing:-0.01em;color:#F0F6FC;margin-bottom:18px;">
                  Bclean <span style="color:#3FB950;font-weight:600;font-size:12px;letter-spacing:0.08em;">INVEST</span>
                </div>
                <h1 style="margin:0 0 12px;font-size:20px;font-weight:700;color:#F0F6FC;">
                  Redefinição de senha
                </h1>
                <p style="margin:0 0 16px;font-size:14px;line-height:1.6;color:#C9D1D9;">
                  Olá, <strong>{safe_name}</strong>. Recebemos um pedido para redefinir a senha da sua conta.
                  Clique no botão abaixo para escolher uma nova senha:
                </p>
                <div style="margin:24px 0;">
                  <a href="{safe_url}"
                     style="display:inline-block;padding:12px 22px;background-color:#238636;color:#FFFFFF;text-decoration:none;border-radius:8px;font-size:14px;font-weight:600;">
                    Redefinir minha senha
                  </a>
                </div>
                <p style="margin:0 0 12px;font-size:12.5px;line-height:1.5;color:#8B949E;">
                  Este link é de uso único e expira em <strong>{ttl_minutes} minutos</strong>.
                  Se o botão não abrir, copie e cole este endereço no navegador:
                </p>
                <p style="margin:0 0 18px;font-size:12px;word-break:break-all;color:#58A6FF;">
                  {safe_url}
                </p>
                <hr style="border:none;border-top:1px solid #21262D;margin:18px 0;" />
                <p style="margin:0;font-size:12px;line-height:1.5;color:#8B949E;">
                  Se você não solicitou a troca de senha, ignore esta mensagem. Nenhuma alteração foi feita na sua conta.
                </p>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""
    return text_body, html_body


def send_password_reset_email(to_email: str, full_name: str, reset_url: str, ttl_minutes: int) -> bool:
    """Send password reset email via Resend HTTP API or SMTP.

    Returns True when sent via a configured provider, False if no provider is configured
    or delivery failed (errors are logged without exposing the reset token).
    """
    settings = get_settings()
    subject = "Redefinição de senha — Bclean Invest"
    text_body, html_body = _build_reset_email_bodies(full_name, reset_url, ttl_minutes)

    from_email = (settings.smtp_from_email or "no-reply@bclean.ia.br").strip()
    from_name = (settings.smtp_from_name or "Bclean Invest").strip()
    from_header = f"{from_name} <{from_email}>"

    # 1. Resend HTTP API (preferred on cloud VMs where SMTP ports may be restricted)
    resend_key = (settings.resend_api_key or "").strip()
    if resend_key:
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.post(
                    "https://api.resend.com/emails",
                    headers={
                        "Authorization": f"Bearer {resend_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "from": from_header,
                        "to": [to_email],
                        "subject": subject,
                        "text": text_body,
                        "html": html_body,
                    },
                )
                if resp.status_code < 300:
                    return True
                logger.warning("Resend email delivery failed (status=%s)", resp.status_code)
                return False
        except httpx.HTTPError as exc:
            logger.warning("Resend HTTP error during password reset email: %s", exc.__class__.__name__)
            return False

    # 2. SMTP (Gmail App Password, Brevo, AWS SES, Zoho, etc.)
    smtp_host = (settings.smtp_host or "").strip()
    if smtp_host:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = from_header
        msg["To"] = to_email
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")

        try:
            context = ssl.create_default_context()
            if settings.smtp_use_ssl:
                with smtplib.SMTP_SSL(smtp_host, settings.smtp_port, timeout=15, context=context) as server:
                    if settings.smtp_user and settings.smtp_password:
                        server.login(settings.smtp_user, settings.smtp_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(smtp_host, settings.smtp_port, timeout=15) as server:
                    server.ehlo()
                    if settings.smtp_use_tls:
                        server.starttls(context=context)
                        server.ehlo()
                    if settings.smtp_user and settings.smtp_password:
                        server.login(settings.smtp_user, settings.smtp_password)
                    server.send_message(msg)
            return True
        except Exception as exc:
            logger.warning("SMTP delivery failed (%s): %s", smtp_host, exc.__class__.__name__)
            return False

    logger.warning(
        "Email provider not configured (set RESEND_API_KEY or SMTP_HOST/SMTP_USER/SMTP_PASSWORD) — "
        "password reset email not sent to %s",
        to_email,
    )
    return False

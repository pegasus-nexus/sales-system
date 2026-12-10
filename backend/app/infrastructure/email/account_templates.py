"""
Plantillas de correo de seguridad de cuentas: invitación, restablecimiento de
contraseña, código de verificación y avisos de seguridad.

Todo dato que viene del usuario (nombres, empresa, correo) se escapa antes de
insertarlo en el HTML.
"""

from html import escape

_BRAND = "Pegasus Nexus"


def _layout(title: str, body_html: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{escape(title)}</title>
</head>
<body style="margin:0;padding:0;background:#f3f4f6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#111827;">
  <div style="padding:32px 12px;">
    <div style="max-width:520px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;border-radius:14px;overflow:hidden;">
      <div style="background:#4f46e5;padding:20px 28px;color:#ffffff;font-weight:700;font-size:16px;">{_BRAND}</div>
      <div style="padding:28px;font-size:15px;line-height:1.6;">
        <h1 style="font-size:20px;margin:0 0 16px 0;">{escape(title)}</h1>
        {body_html}
      </div>
      <div style="padding:16px 28px;border-top:1px solid #e5e7eb;font-size:12px;color:#6b7280;">
        Este es un correo automático de seguridad. No respondas a este mensaje.
      </div>
    </div>
  </div>
</body>
</html>"""


def _button(url: str, label: str) -> str:
    safe_url = escape(url, quote=True)
    return (
        f'<p style="margin:24px 0;"><a href="{safe_url}" '
        'style="background:#4f46e5;color:#ffffff;text-decoration:none;padding:12px 22px;'
        f'border-radius:10px;font-weight:600;display:inline-block;">{escape(label)}</a></p>'
        f'<p style="font-size:12px;color:#6b7280;word-break:break-all;">Si el botón no funciona, copia este enlace: {safe_url}</p>'
    )


def render_invitation_email(
    user_name: str, business_name: str | None, inviter_name: str, url: str, expire_hours: int
) -> tuple[str, str]:
    name = user_name.strip() or "Hola"
    business = business_name or _BRAND
    subject_title = f"Te invitaron a {business}"
    html = _layout(
        subject_title,
        f"<p>Hola {escape(name)},</p>"
        f"<p><strong>{escape(inviter_name)}</strong> te invitó a unirte a "
        f"<strong>{escape(business)}</strong>. Para activar tu cuenta, crea tu contraseña:</p>"
        + _button(url, "Activar mi cuenta")
        + f"<p>El enlace es válido por {expire_hours} horas y solo se puede usar una vez.</p>",
    )
    text = (
        f"Hola {name},\n\n{inviter_name} te invitó a unirte a {business}.\n"
        f"Activa tu cuenta y crea tu contraseña aquí:\n{url}\n\n"
        f"El enlace es válido por {expire_hours} horas y solo se puede usar una vez."
    )
    return html, text


def render_password_reset_email(user_name: str, url: str, expire_minutes: int) -> tuple[str, str]:
    name = user_name.strip() or "Hola"
    html = _layout(
        "Restablece tu contraseña",
        f"<p>Hola {escape(name)},</p>"
        "<p>Recibimos una solicitud para restablecer la contraseña de tu cuenta.</p>"
        + _button(url, "Crear nueva contraseña")
        + f"<p>El enlace es válido por {expire_minutes} minutos y solo se puede usar una vez. "
        "Si no lo pediste tú, ignora este correo: tu contraseña no cambiará.</p>",
    )
    text = (
        f"Hola {name},\n\nPara restablecer tu contraseña ingresa a:\n{url}\n\n"
        f"El enlace es válido por {expire_minutes} minutos. Si no lo pediste, ignora este correo."
    )
    return html, text


def render_email_code_email(user_name: str, code: str, expire_minutes: int) -> tuple[str, str]:
    name = user_name.strip() or "Hola"
    html = _layout(
        "Tu código de verificación",
        f"<p>Hola {escape(name)},</p>"
        "<p>Usa este código para confirmar tu correo electrónico:</p>"
        f'<p style="font-size:32px;font-weight:700;letter-spacing:8px;margin:20px 0;">{escape(code)}</p>'
        f"<p>Vence en {expire_minutes} minutos. Si no lo pediste tú, ignora este correo.</p>",
    )
    text = (
        f"Hola {name},\n\nTu código de verificación es: {code}\n"
        f"Vence en {expire_minutes} minutos. Si no lo pediste, ignora este correo."
    )
    return html, text


def render_security_notice_email(user_name: str, event_description: str) -> tuple[str, str]:
    """Aviso al titular de que algo cambió en su cuenta."""
    name = user_name.strip() or "Hola"
    html = _layout(
        "Aviso de seguridad de tu cuenta",
        f"<p>Hola {escape(name)},</p>"
        f"<p>{escape(event_description)}</p>"
        "<p>Si fuiste tú, no necesitas hacer nada. Si no reconoces este cambio, "
        "contacta de inmediato al administrador de tu empresa.</p>",
    )
    text = (
        f"Hola {name},\n\n{event_description}\n\n"
        "Si no reconoces este cambio, contacta de inmediato al administrador de tu empresa."
    )
    return html, text

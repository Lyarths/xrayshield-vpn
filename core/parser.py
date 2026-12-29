"""Parser for VLESS and VMess share links (vless:// and vmess://)."""

from __future__ import annotations

import base64
import json
from typing import Iterable
from urllib.parse import parse_qs, unquote, unquote_plus, urlparse

from core.models import ServerProfile


class ProfileParseError(ValueError):
    """Raised when a VLESS or VMess link cannot be parsed."""


def _parse_bool(value: object, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default


def _decode_base64_padded(data: str) -> str:
    """Decode standard or URL-safe base64 strings with automatic padding."""
    cleaned = data.strip().replace("\n", "").replace("\r", "")
    # Add missing '=' padding
    padding = (-len(cleaned)) % 4
    if padding:
        cleaned += "=" * padding
    try:
        return base64.b64decode(cleaned).decode("utf-8")
    except Exception:
        return base64.urlsafe_b64decode(cleaned).decode("utf-8")


def parse_vless_uri(uri: str) -> ServerProfile:
    """Parse a vless:// URI into a ServerProfile."""
    raw = uri.strip()
    if not raw.lower().startswith("vless://"):
        raise ProfileParseError("Link 'vless://' ile başlamalıdır.")

    parsed = urlparse(raw)
    if not parsed.hostname:
        raise ProfileParseError("VLESS linkinde sunucu adresi (address) bulunamadı.")
    if not parsed.username:
        raise ProfileParseError("VLESS linkinde UUID bulunamadı.")

    port = parsed.port or 443
    qs = {k.lower(): v[0] for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}

    network = (qs.get("type") or qs.get("net") or "tcp").strip().lower()
    if network == "websocket":
        network = "ws"

    security = (qs.get("security") or "none").strip().lower()
    if security not in ("none", "tls", "reality"):
        security = "tls" if security else "none"

    sni = unquote(qs.get("sni") or qs.get("servername") or qs.get("peer") or "").strip()
    host = unquote(qs.get("host") or "").strip()
    path = unquote(qs.get("path") or "/").strip() or "/"
    service_name = unquote(qs.get("servicename") or "").strip()
    if network == "grpc" and not service_name and path != "/":
        service_name = path.lstrip("/")

    # Check both allowInsecure and insecure keys; default True if unspecified?
    # Keep explicit flag if present, else default True for DPI/SNI spoofing safety.
    allow_insecure_raw = qs.get("allowinsecure", qs.get("insecure"))
    allow_insecure = _parse_bool(allow_insecure_raw, default=True)

    name = unquote_plus(parsed.fragment).strip() if parsed.fragment else f"VLESS-{parsed.hostname}:{port}"

    return ServerProfile(
        name=name,
        protocol="vless",
        address=parsed.hostname,
        port=int(port),
        uuid=unquote(parsed.username).strip(),
        encryption=(qs.get("encryption") or "none").strip(),
        flow=(qs.get("flow") or "").strip(),
        network=network,
        host=host,
        path=path,
        service_name=service_name,
        header_type=(qs.get("headertype") or "none").strip(),
        security=security,
        sni=sni,
        alpn=unquote(qs.get("alpn") or "").strip(),
        fingerprint=(qs.get("fp") or "chrome").strip(),
        allow_insecure=allow_insecure,
        pinned_cert_sha256=unquote(qs.get("pcs") or "").strip(),
        verify_cert_name=unquote(qs.get("vcn") or "").strip(),
        public_key=unquote(qs.get("pbk") or "").strip(),
        short_id=unquote(qs.get("sid") or "").strip(),
        spider_x=unquote(qs.get("spx") or "").strip(),
    )


def parse_vmess_uri(uri: str) -> ServerProfile:
    """Parse a vmess:// (Base64 JSON) URI into a ServerProfile."""
    raw = uri.strip()
    if not raw.lower().startswith("vmess://"):
        raise ProfileParseError("Link 'vmess://' ile başlamalıdır.")

    encoded = raw[len("vmess://") :].strip()
    if not encoded:
        raise ProfileParseError("VMess link içeriği boş.")

    try:
        decoded_json = _decode_base64_padded(encoded)
        data = json.loads(decoded_json)
    except Exception as exc:
        raise ProfileParseError(f"VMess Base64/JSON çözümlenemedi: {exc}") from exc

    if not isinstance(data, dict):
        raise ProfileParseError("VMess JSON formatı geçersiz.")

    address = str(data.get("add") or "").strip()
    user_id = str(data.get("id") or "").strip()
    if not address or not user_id:
        raise ProfileParseError("VMess linkinde 'add' (sunucu) veya 'id' (UUID) eksik.")

    try:
        port = int(data.get("port") or 443)
    except (TypeError, ValueError) as exc:
        raise ProfileParseError("VMess port numarası geçersiz.") from exc

    network = str(data.get("net") or "tcp").strip().lower()
    if network == "websocket":
        network = "ws"

    tls_field = str(data.get("tls") or "").strip().lower()
    security = "tls" if tls_field in ("tls", "1", "true") else ("reality" if tls_field == "reality" else "none")

    sni = str(data.get("sni") or "").strip()
    host = str(data.get("host") or "").strip()
    path = str(data.get("path") or "/").strip() or "/"
    service_name = path.lstrip("/") if network == "grpc" else ""

    # Fallback SNI to host or address when TLS is enabled
    if security == "tls" and not sni:
        sni = host or address

    allow_insecure_raw = data.get("allowInsecure", data.get("skip-cert-verify"))
    allow_insecure = _parse_bool(allow_insecure_raw, default=True)

    name = str(data.get("ps") or "").strip() or f"VMess-{address}:{port}"

    try:
        alter_id = int(data.get("aid") or 0)
    except (TypeError, ValueError):
        alter_id = 0

    return ServerProfile(
        name=name,
        protocol="vmess",
        address=address,
        port=port,
        uuid=user_id,
        encryption=str(data.get("scy") or "auto").strip(),
        alter_id=alter_id,
        network=network,
        host=host,
        path=path,
        service_name=service_name,
        header_type=str(data.get("type") or "none").strip(),
        security=security,
        sni=sni,
        alpn=str(data.get("alpn") or "").strip(),
        fingerprint=str(data.get("fp") or "chrome").strip(),
        allow_insecure=allow_insecure,
    )


def parse_trojan_uri(uri: str) -> ServerProfile:
    """Parse a trojan:// URI into a ServerProfile."""
    raw = uri.strip()
    if not raw.lower().startswith("trojan://"):
        raise ProfileParseError("Link 'trojan://' ile başlamalıdır.")

    parsed = urlparse(raw)
    if not parsed.hostname:
        raise ProfileParseError("Trojan linkinde sunucu adresi (address) bulunamadı.")
    if not parsed.username:
        raise ProfileParseError("Trojan linkinde şifre (password) bulunamadı.")

    port = parsed.port or 443
    qs = {k.lower(): v[0] for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}

    network = (qs.get("type") or qs.get("net") or "tcp").strip().lower()
    if network == "websocket":
        network = "ws"

    # Trojan defaults to TLS unless explicitly set to none/reality
    security = (qs.get("security") or "tls").strip().lower()
    if security not in ("none", "tls", "reality"):
        security = "tls"

    sni = unquote(qs.get("sni") or qs.get("peer") or qs.get("servername") or parsed.hostname).strip()
    host = unquote(qs.get("host") or "").strip()
    path = unquote(qs.get("path") or "/").strip() or "/"
    service_name = unquote(qs.get("servicename") or "").strip()
    allow_insecure = _parse_bool(qs.get("allowinsecure", qs.get("insecure")), default=True)
    name = unquote_plus(parsed.fragment).strip() if parsed.fragment else f"Trojan-{parsed.hostname}:{port}"

    return ServerProfile(
        name=name,
        protocol="trojan",
        address=parsed.hostname,
        port=int(port),
        uuid=unquote(parsed.username).strip(),  # Trojan password stored in uuid field
        encryption="none",
        network=network,
        host=host,
        path=path,
        service_name=service_name,
        header_type=(qs.get("headertype") or "none").strip(),
        security=security,
        sni=sni,
        alpn=unquote(qs.get("alpn") or "").strip(),
        fingerprint=(qs.get("fp") or "chrome").strip(),
        allow_insecure=allow_insecure,
        pinned_cert_sha256=unquote(qs.get("pcs") or "").strip(),
        verify_cert_name=unquote(qs.get("vcn") or "").strip(),
    )


def parse_uri(uri: str) -> ServerProfile:
    """Parse a vless://, vmess://, or trojan:// link."""
    cleaned = uri.strip()
    lower = cleaned.lower()
    if lower.startswith("vless://"):
        return parse_vless_uri(cleaned)
    if lower.startswith("vmess://"):
        return parse_vmess_uri(cleaned)
    if lower.startswith("trojan://"):
        return parse_trojan_uri(cleaned)
    raise ProfileParseError(
        "Desteklenmeyen protokol. Yalnızca 'vless://', 'vmess://' ve 'trojan://' desteklenir."
    )


def parse_bulk_uris(text: str) -> tuple[list[ServerProfile], list[str]]:
    """Parse one or multiple newline-separated URIs from clipboard text."""
    profiles: list[ServerProfile] = []
    errors: list[str] = []

    lines: Iterable[str] = (line.strip() for line in text.splitlines() if line.strip())
    for line in lines:
        try:
            profiles.append(parse_uri(line))
        except ProfileParseError as exc:
            errors.append(f"{line[:40]}... -> {exc}")

    return profiles, errors

"""Network diagnostics: TCP latency ping, active IP check, and clock skew check."""

from __future__ import annotations

import email.utils
import hashlib
import json
import socket
import ssl
import struct
import time
import urllib.request
from datetime import datetime, timezone

from core.constants import (
    CLOCK_DRIFT_WARN_SECONDS,
    HTTP_HOST,
    HTTP_PORT,
    IP_CHECK_URL,
)


def tcp_ping(host: str, port: int, timeout: float = 3.0) -> int | None:
    """Measure TCP handshake latency in milliseconds. Returns None on failure."""
    start = time.perf_counter()
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            return max(1, elapsed_ms)
    except OSError:
        return None


def fetch_peer_cert_sha256(
    host: str,
    port: int,
    sni: str | None = None,
    timeout: float = 4.0,
) -> str | None:
    """Fetch server's leaf TLS certificate SHA-256 hex digest for Xray v26+ pinning."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    server_hostname = (sni or host or "").strip() or None
    try:
        with socket.create_connection((host, int(port)), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=server_hostname) as ssock:
                der_cert = ssock.getpeercert(binary_form=True)
                if not der_cert:
                    return None
                return hashlib.sha256(der_cert).hexdigest()
    except OSError:
        return None


def fetch_public_ip(use_local_proxy: bool = False, timeout: float = 6.0) -> tuple[str | None, str | None]:
    """Query api.ipify.org to return (ip_address, error_message)."""
    try:
        if use_local_proxy:
            proxy_handler = urllib.request.ProxyHandler({
                "http": f"http://{HTTP_HOST}:{HTTP_PORT}",
                "https": f"http://{HTTP_HOST}:{HTTP_PORT}",
            })
            opener = urllib.request.build_opener(proxy_handler)
        else:
            # Explicitly bypass system proxy when checking direct IP
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        req = urllib.request.Request(
            IP_CHECK_URL,
            headers={"User-Agent": "XrayShield-VPN-Client/1.0"},
        )
        with opener.open(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            ip = str(data.get("ip", "")).strip()
            return (ip or None), None
    except Exception as exc:
        return None, str(exc)


def _query_ntp_utc(server: str = "pool.ntp.org", timeout: float = 2.5) -> float | None:
    """Query an NTP server via UDP/123 and return UTC epoch timestamp."""
    NTP_DELTA = 2208988800  # 1900 -> 1970 epoch offset
    packet = b"\x1b" + 47 * b"\x00"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.sendto(packet, (server, 123))
            data, _ = sock.recvfrom(48)
            if len(data) < 48:
                return None
            tx_seconds = struct.unpack("!I", data[40:44])[0]
            return float(tx_seconds - NTP_DELTA)
    except OSError:
        return None


def _query_http_date_utc(timeout: float = 3.5) -> float | None:
    """Fallback: read UTC timestamp from HTTPS Date response header."""
    for url in ("https://www.cloudflare.com", "https://www.google.com", "https://1.1.1.1"):
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "XrayShield/1.0"})
            with opener.open(req, timeout=timeout) as resp:
                date_header = resp.headers.get("Date")
                if date_header:
                    dt = email.utils.parsedate_to_datetime(date_header)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    return dt.timestamp()
        except Exception:
            continue
    return None


def check_clock_drift() -> tuple[float | None, bool]:
    """Check system clock skew in seconds.

    Returns:
        (drift_seconds, is_warning) where drift_seconds is abs(local - remote)
        or None if time servers could not be reached.
    """
    remote_ts = _query_ntp_utc()
    if remote_ts is None:
        remote_ts = _query_http_date_utc()
    if remote_ts is None:
        return None, False

    local_ts = datetime.now(timezone.utc).timestamp()
    drift = abs(local_ts - remote_ts)
    return drift, drift > CLOCK_DRIFT_WARN_SECONDS

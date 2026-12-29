"""Xray-core config.json generator with DoH DNS leak protection and DPI bypass."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.constants import (
    DOH_SERVERS,
    HTTP_HOST,
    HTTP_PORT,
    SOCKS_HOST,
    SOCKS_PORT,
    STATS_API_HOST,
    STATS_API_PORT,
)
from core.models import ServerProfile


def _build_stream_settings(
    profile: ServerProfile,
    pinned_cert_sha256_override: str | None = None,
    enable_fragment: bool = False,
) -> dict[str, Any]:
    """Construct Xray outbound streamSettings for transport and TLS/Reality."""
    network = (profile.network or "tcp").lower()
    security = (profile.security or "none").lower()

    stream: dict[str, Any] = {
        "network": network,
        "security": security,
    }

    # --- Security Settings ---
    if security == "tls":
        effective_sni = profile.sni or profile.host or profile.address
        tls_settings: dict[str, Any] = {
            "serverName": effective_sni,
        }
        # Xray-core v26+ removed "allowInsecure" and migrated to
        # "pinnedPeerCertSha256" (pcs) and "verifyPeerCertByName" (vcn).
        effective_pcs = (pinned_cert_sha256_override or profile.pinned_cert_sha256 or "").strip()
        if effective_pcs:
            tls_settings["pinnedPeerCertSha256"] = effective_pcs
        elif profile.verify_cert_name:
            tls_settings["verifyPeerCertByName"] = profile.verify_cert_name
        elif profile.allow_insecure:
            # Fallback when cert hash could not be fetched ahead of time
            real_target = profile.host or profile.address
            if real_target and real_target.lower() != effective_sni.lower():
                tls_settings["verifyPeerCertByName"] = real_target

        if profile.fingerprint:
            tls_settings["fingerprint"] = profile.fingerprint
        if profile.alpn:
            alpn_list = [item.strip() for item in profile.alpn.split(",") if item.strip()]
            if alpn_list:
                tls_settings["alpn"] = alpn_list
        stream["tlsSettings"] = tls_settings

    elif security == "reality":
        reality_settings: dict[str, Any] = {
            "show": False,
            "fingerprint": profile.fingerprint or "chrome",
            "serverName": profile.sni or profile.host or profile.address,
            "publicKey": profile.public_key,
            "shortId": profile.short_id,
            "spiderX": profile.spider_x or "/",
        }
        stream["realitySettings"] = reality_settings

    # --- Transport Settings ---
    if network == "ws":
        ws_settings: dict[str, Any] = {
            "path": profile.path or "/",
        }
        effective_host = profile.host or profile.address
        if effective_host:
            ws_settings["host"] = effective_host
        stream["wsSettings"] = ws_settings

    elif network == "httpupgrade":
        httpupgrade: dict[str, Any] = {
            "path": profile.path or "/",
        }
        if profile.host:
            httpupgrade["host"] = profile.host
        stream["httpupgradeSettings"] = httpupgrade

    elif network == "grpc":
        stream["grpcSettings"] = {
            "serviceName": profile.service_name or profile.path.lstrip("/") or "",
            "multiMode": False,
        }

    elif network == "tcp":
        if profile.header_type and profile.header_type.lower() == "http":
            stream["tcpSettings"] = {
                "header": {
                    "type": "http",
                    "request": {
                        "version": "1.1",
                        "method": "GET",
                        "path": [profile.path or "/"],
                        "headers": {
                            "Host": [profile.host or profile.address],
                            "User-Agent": [
                                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                "AppleWebKit/537.36 (KHTML, like Gecko) "
                                "Chrome/124.0.0.0 Safari/537.36"
                            ],
                            "Accept-Encoding": ["gzip, deflate"],
                            "Connection": ["keep-alive"],
                            "Pragma": "no-cache",
                        },
                    },
                }
            }

    if enable_fragment and security in ("tls", "reality"):
        stream["sockopt"] = {
            "dialerProxy": "fragment-out",
        }

    return stream


def _build_proxy_outbound(
    profile: ServerProfile,
    pinned_cert_sha256_override: str | None = None,
    enable_fragment: bool = False,
) -> dict[str, Any]:
    """Construct the primary VLESS or VMess outbound block."""
    protocol = profile.protocol.lower()

    if protocol == "vless":
        user: dict[str, Any] = {
            "id": profile.uuid,
            "encryption": profile.encryption or "none",
        }
        if profile.flow:
            user["flow"] = profile.flow

        settings = {
            "vnext": [
                {
                    "address": profile.address,
                    "port": int(profile.port),
                    "users": [user],
                }
            ]
        }
    elif protocol == "vmess":
        settings = {
            "vnext": [
                {
                    "address": profile.address,
                    "port": int(profile.port),
                    "users": [
                        {
                            "id": profile.uuid,
                            "alterId": int(profile.alter_id),
                            "security": profile.encryption or "auto",
                        }
                    ],
                }
            ]
        }
    elif protocol == "trojan":
        settings = {
            "servers": [
                {
                    "address": profile.address,
                    "port": int(profile.port),
                    "password": profile.uuid,
                }
            ]
        }
    else:
        raise ValueError(f"Desteklenmeyen protokol: {profile.protocol}")

    return {
        "tag": "proxy",
        "protocol": protocol,
        "settings": settings,
        "streamSettings": _build_stream_settings(
            profile,
            pinned_cert_sha256_override=pinned_cert_sha256_override,
            enable_fragment=enable_fragment,
        ),
    }


def generate_xray_config(
    profile: ServerProfile,
    *,
    socks_host: str = SOCKS_HOST,
    socks_port: int = SOCKS_PORT,
    http_host: str = HTTP_HOST,
    http_port: int = HTTP_PORT,
    enable_doh: bool = True,
    enable_fragment: bool = False,
    enable_stats: bool = True,
    stats_host: str = STATS_API_HOST,
    stats_port: int = STATS_API_PORT,
    log_level: str = "warning",
    pinned_cert_sha256_override: str | None = None,
) -> dict[str, Any]:
    """Generate a complete Xray-core configuration dictionary."""
    config: dict[str, Any] = {
        "log": {
            "loglevel": log_level,
        },
        "inbounds": [
            {
                "tag": "socks-in",
                "listen": socks_host,
                "port": int(socks_port),
                "protocol": "socks",
                "settings": {
                    "auth": "noauth",
                    "udp": True,
                },
                "sniffing": {
                    "enabled": True,
                    "destOverride": ["http", "tls", "quic"],
                    "routeOnly": False,
                },
            },
            {
                "tag": "http-in",
                "listen": http_host,
                "port": int(http_port),
                "protocol": "http",
                "settings": {
                    "allowTransparent": False,
                },
                "sniffing": {
                    "enabled": True,
                    "destOverride": ["http", "tls", "quic"],
                    "routeOnly": False,
                },
            },
        ],
        "outbounds": [
            _build_proxy_outbound(
                profile,
                pinned_cert_sha256_override=pinned_cert_sha256_override,
                enable_fragment=enable_fragment,
            ),
            {
                "tag": "direct",
                "protocol": "freedom",
                "settings": {},
                "streamSettings": {
                    "sockopt": {
                        "domainStrategy": "UseIP",
                    }
                },
            },
            {
                "tag": "block",
                "protocol": "blackhole",
                "settings": {},
            },
            {
                "tag": "dns-out",
                "protocol": "dns",
            },
        ],
        "routing": {
            "domainStrategy": "AsIs",
            "rules": [
                {
                    "type": "field",
                    "inboundTag": ["socks-in", "http-in"],
                    "port": "53",
                    "outboundTag": "dns-out",
                },
                {
                    "type": "field",
                    "ip": [
                        "127.0.0.0/8",
                        "10.0.0.0/8",
                        "172.16.0.0/12",
                        "192.168.0.0/16",
                        "::1/128",
                    ],
                    "outboundTag": "direct",
                },
                {
                    "type": "field",
                    "network": "tcp,udp",
                    "outboundTag": "proxy",
                },
            ],
        },
    }

    if enable_fragment and profile.security.lower() in ("tls", "reality"):
        config["outbounds"].append(
            {
                "tag": "fragment-out",
                "protocol": "freedom",
                "settings": {
                    "fragment": {
                        "packets": "tlshello",
                        "length": "20-50",
                        "interval": "5-15",
                    }
                },
            }
        )

    if enable_stats:
        config["stats"] = {}
        config["api"] = {
            "tag": "api",
            "listen": f"{stats_host}:{int(stats_port)}",
            "services": ["StatsService"],
        }
        config["policy"] = {
            "system": {
                "statsOutboundUplink": True,
                "statsOutboundDownlink": True,
            }
        }

    if enable_doh:
        # DNS over HTTPS routed through proxy to prevent local ISP/corporate DNS leaks
        config["dns"] = {
            "servers": list(DOH_SERVERS),
            "queryStrategy": "UseIPv4",
            "disableFallback": False,
        }

    return config


def write_xray_config(
    profile: ServerProfile,
    output_path: Path,
    **kwargs: Any,
) -> dict[str, Any]:
    """Generate and persist Xray config.json to disk."""
    config = generate_xray_config(profile, **kwargs)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(config, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return config

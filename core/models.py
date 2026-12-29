"""Data models for VPN server profiles."""

from __future__ import annotations

import base64
import json
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import quote, urlencode


@dataclass
class ServerProfile:
    """Represents a parsed VLESS or VMess server configuration."""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = "Adsız Sunucu"
    protocol: str = "vless"  # "vless" or "vmess"
    address: str = ""
    port: int = 443
    uuid: str = ""

    # Encryption / Auth
    encryption: str = "none"  # VLESS: "none", VMess: "auto" / "aes-128-gcm" / etc.
    alter_id: int = 0  # VMess legacy alterId
    flow: str = ""  # e.g., xtls-rprx-vision

    # Transport ("tcp", "ws", "grpc", "httpupgrade", "h2")
    network: str = "tcp"
    host: str = ""
    path: str = "/"
    service_name: str = ""  # gRPC serviceName
    header_type: str = "none"  # TCP header type

    # Security ("none", "tls", "reality")
    security: str = "tls"
    sni: str = ""
    alpn: str = ""
    fingerprint: str = "chrome"  # uTLS fingerprint
    allow_insecure: bool = True  # Enables SNI mismatch handling (verifyPeerCertByName in Xray v26+)
    pinned_cert_sha256: str = ""  # Optional Xray v26+ pinnedPeerCertSha256 (pcs)
    verify_cert_name: str = ""  # Optional Xray v26+ verifyPeerCertByName (vcn)

    # Reality-specific parameters
    public_key: str = ""
    short_id: str = ""
    spider_x: str = ""

    # Runtime metadata (not strictly part of URI)
    latency_ms: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize profile to dictionary for JSON storage."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ServerProfile":
        """Deserialize profile safely from dictionary."""
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        if "port" in filtered:
            filtered["port"] = int(filtered["port"])
        if "alter_id" in filtered:
            filtered["alter_id"] = int(filtered["alter_id"])
        if "allow_insecure" in filtered:
            filtered["allow_insecure"] = bool(filtered["allow_insecure"])
        return cls(**filtered)

    def to_uri(self) -> str:
        """Export this profile back to a shareable vless://, vmess://, or trojan:// URI."""
        proto = self.protocol.lower()
        if proto == "vmess":
            payload = {
                "v": "2",
                "ps": self.name,
                "add": self.address,
                "port": str(self.port),
                "id": self.uuid,
                "aid": str(self.alter_id),
                "scy": self.encryption or "auto",
                "net": self.network or "tcp",
                "type": self.header_type or "none",
                "host": self.host,
                "path": self.path if self.network != "grpc" else (self.service_name or self.path),
                "tls": "tls" if self.security == "tls" else "",
                "sni": self.sni,
                "alpn": self.alpn,
                "fp": self.fingerprint,
                "allowInsecure": 1 if self.allow_insecure else 0,
            }
            raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            return "vmess://" + base64.b64encode(raw).decode("ascii")

        params: dict[str, str] = {
            "encryption": self.encryption or "none",
            "security": self.security or "none",
            "type": self.network or "tcp",
        }
        if self.sni:
            params["sni"] = self.sni
        if self.host:
            params["host"] = self.host
        if self.network in ("ws", "httpupgrade", "h2") and self.path:
            params["path"] = self.path
        if self.network == "grpc" and (self.service_name or self.path):
            params["serviceName"] = self.service_name or self.path.lstrip("/")
        if self.flow:
            params["flow"] = self.flow
        if self.fingerprint:
            params["fp"] = self.fingerprint
        if self.alpn:
            params["alpn"] = self.alpn
        if self.security == "reality":
            if self.public_key:
                params["pbk"] = self.public_key
            if self.short_id:
                params["sid"] = self.short_id
            if self.spider_x:
                params["spx"] = self.spider_x
        if self.allow_insecure:
            params["allowInsecure"] = "1"

        query = urlencode(params)
        fragment = quote(self.name or f"{self.address}:{self.port}", safe="")
        host_part = f"[{self.address}]" if ":" in self.address and not self.address.startswith("[") else self.address
        scheme = "trojan" if proto == "trojan" else "vless"
        return f"{scheme}://{self.uuid}@{host_part}:{self.port}?{query}#{fragment}"

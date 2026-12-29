"""Unit tests for VLESS/VMess/Trojan parser, Xray config generator, and profile store."""

from __future__ import annotations

import base64
import json
import tempfile
import unittest
from pathlib import Path

from core.config_generator import generate_xray_config
from core.constants import DEFAULT_PROFILE_URIS, DOH_SERVERS, HTTP_PORT, SOCKS_PORT
from core.parser import ProfileParseError, parse_bulk_uris, parse_uri
from core.profile_store import ProfileStore

SAMPLE_VLESS_WS_URI = (
    "vless://11111111-2222-3333-4444-555555555555@ws.example.com:443"
    "?path=%2Fvlws&security=tls&encryption=none&type=ws"
    "&sni=www.microsoft.com&allowInsecure=1#Sample-VLESS-443"
)
SAMPLE_VLESS_ALT_URI = (
    "vless://22222222-3333-4444-5555-666666666666@alt.example.net:2087"
    "?encryption=none&security=tls&sni=microsoft.com&type=ws"
    "&host=alt.example.net&path=%2Fvless&allowInsecure=1#Sample-VLESS-2087"
)
SAMPLE_TROJAN_URI = (
    "trojan://sample-password@trojan.example.org:443"
    "?sni=trojan.example.org&allowInsecure=1&type=tcp"
    "&fp=chrome#Sample-Trojan-443"
)


class TestParserAndConfig(unittest.TestCase):
    def test_vless_ws_profiles_parse_accurately(self) -> None:
        p1 = parse_uri(SAMPLE_VLESS_WS_URI)
        self.assertEqual(p1.protocol, "vless")
        self.assertEqual(p1.uuid, "11111111-2222-3333-4444-555555555555")
        self.assertEqual(p1.address, "ws.example.com")
        self.assertEqual(p1.port, 443)
        self.assertEqual(p1.encryption, "none")
        self.assertEqual(p1.security, "tls")
        self.assertEqual(p1.sni, "www.microsoft.com")
        self.assertEqual(p1.network, "ws")
        self.assertEqual(p1.path, "/vlws")
        self.assertTrue(p1.allow_insecure)
        self.assertEqual(p1.name, "Sample-VLESS-443")

        p2 = parse_uri(SAMPLE_VLESS_ALT_URI)
        self.assertEqual(p2.address, "alt.example.net")
        self.assertEqual(p2.port, 2087)
        self.assertEqual(p2.sni, "microsoft.com")

    def test_vless_reality_grpc_parse_and_config(self) -> None:
        uri = (
            "vless://11111111-2222-3333-4444-555555555555@example.com:443"
            "?encryption=none&security=reality&sni=www.apple.com&fp=chrome"
            "&pbk=TEST_PUBLIC_KEY&sid=ab12&spx=%2F&type=grpc&serviceName=mygrpc#RealityTest"
        )
        p = parse_uri(uri)
        self.assertEqual(p.security, "reality")
        self.assertEqual(p.network, "grpc")
        self.assertEqual(p.service_name, "mygrpc")
        self.assertEqual(p.public_key, "TEST_PUBLIC_KEY")
        self.assertEqual(p.short_id, "ab12")

        cfg = generate_xray_config(p)
        outbound = cfg["outbounds"][0]
        self.assertEqual(outbound["streamSettings"]["security"], "reality")
        self.assertEqual(outbound["streamSettings"]["realitySettings"]["publicKey"], "TEST_PUBLIC_KEY")
        self.assertEqual(outbound["streamSettings"]["grpcSettings"]["serviceName"], "mygrpc")

    def test_vmess_base64_parse_and_config(self) -> None:
        vmess_payload = {
            "v": "2",
            "ps": "VMess-WS-Test",
            "add": "vm.example.net",
            "port": "8443",
            "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "aid": "0",
            "scy": "auto",
            "net": "ws",
            "type": "none",
            "host": "vm.example.net",
            "path": "/ws-path",
            "tls": "tls",
            "sni": "api.whatsapp.net",
            "allowInsecure": 1,
        }
        encoded = base64.b64encode(json.dumps(vmess_payload).encode("utf-8")).decode("ascii")
        p = parse_uri(f"vmess://{encoded}")
        self.assertEqual(p.protocol, "vmess")
        self.assertEqual(p.address, "vm.example.net")
        self.assertEqual(p.port, 8443)
        self.assertEqual(p.sni, "api.whatsapp.net")
        self.assertEqual(p.network, "ws")
        self.assertEqual(p.path, "/ws-path")
        self.assertTrue(p.allow_insecure)

        cfg = generate_xray_config(p)
        tls = cfg["outbounds"][0]["streamSettings"]["tlsSettings"]
        self.assertEqual(cfg["outbounds"][0]["protocol"], "vmess")
        self.assertEqual(tls["serverName"], "api.whatsapp.net")
        self.assertNotIn("allowInsecure", tls)
        self.assertEqual(tls["verifyPeerCertByName"], "vm.example.net")

    def test_generated_config_has_inbounds_and_doh(self) -> None:
        p = parse_uri(SAMPLE_VLESS_ALT_URI)
        cfg = generate_xray_config(p, enable_doh=True)

        inbounds = {ib["tag"]: ib for ib in cfg["inbounds"]}
        self.assertEqual(inbounds["socks-in"]["port"], SOCKS_PORT)
        self.assertEqual(inbounds["http-in"]["port"], HTTP_PORT)
        self.assertEqual(cfg["dns"]["servers"], DOH_SERVERS)

        tls = cfg["outbounds"][0]["streamSettings"]["tlsSettings"]
        self.assertNotIn("allowInsecure", tls)
        self.assertEqual(tls["serverName"], "microsoft.com")
        self.assertEqual(tls["verifyPeerCertByName"], "alt.example.net")

        ws = cfg["outbounds"][0]["streamSettings"]["wsSettings"]
        self.assertEqual(ws["path"], "/vless")
        self.assertEqual(ws["host"], "alt.example.net")

    def test_bulk_parse_and_invalid_uri(self) -> None:
        text = "\n".join([SAMPLE_VLESS_WS_URI, "invalid://abc", SAMPLE_VLESS_ALT_URI])
        profiles, errors = parse_bulk_uris(text)
        self.assertEqual(len(profiles), 2)
        self.assertEqual(len(errors), 1)
        with self.assertRaises(ProfileParseError):
            parse_uri("ss://not-supported")

    def test_profile_store_starts_empty_and_persists_profiles(self) -> None:
        self.assertEqual(DEFAULT_PROFILE_URIS, [])
        with tempfile.TemporaryDirectory() as tmpdir:
            store = ProfileStore(Path(tmpdir) / "profiles.json")
            self.assertEqual(store.load_profiles(), [])

            saved = [parse_uri(SAMPLE_VLESS_WS_URI), parse_uri(SAMPLE_TROJAN_URI)]
            store.save_profiles(saved)

            reloaded = store.load_profiles()
            self.assertEqual(len(reloaded), 2)
            self.assertEqual(reloaded[0].name, "Sample-VLESS-443")
            self.assertEqual(reloaded[1].protocol, "trojan")

    def test_trojan_parse_and_config(self) -> None:
        p = parse_uri(SAMPLE_TROJAN_URI)
        self.assertEqual(p.protocol, "trojan")
        self.assertEqual(p.uuid, "sample-password")
        self.assertEqual(p.address, "trojan.example.org")
        self.assertEqual(p.port, 443)
        self.assertEqual(p.sni, "trojan.example.org")
        cfg = generate_xray_config(p)
        ob = cfg["outbounds"][0]
        self.assertEqual(ob["protocol"], "trojan")
        self.assertEqual(ob["settings"]["servers"][0]["password"], "sample-password")

    def test_tls_fragmentation_and_stats_api_generation(self) -> None:
        p = parse_uri(SAMPLE_VLESS_ALT_URI)
        cfg = generate_xray_config(p, enable_fragment=True, enable_stats=True)

        self.assertEqual(cfg["outbounds"][0]["streamSettings"]["sockopt"]["dialerProxy"], "fragment-out")
        frag_outbounds = [ob for ob in cfg["outbounds"] if ob["tag"] == "fragment-out"]
        self.assertEqual(len(frag_outbounds), 1)
        self.assertEqual(frag_outbounds[0]["settings"]["fragment"]["packets"], "tlshello")
        self.assertIn("stats", cfg)
        self.assertIn("StatsService", cfg["api"]["services"])
        self.assertTrue(cfg["policy"]["system"]["statsOutboundDownlink"])


if __name__ == "__main__":
    unittest.main()

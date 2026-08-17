"""Client for the local setup API exposed by Google Home / Chromecast devices.

When a Home Mini is factory reset it broadcasts an open Wi-Fi network and
serves a small JSON API. That API is what the official app uses to hand the
speaker your Wi-Fi credentials. This module talks to it directly.

Everything here is standard library only.
"""

import json
import socket
import ssl
import urllib.error
import urllib.request

from . import rsa_min

# The gateway address the setup hotspot hands out. Stable across generations.
DEFAULT_SETUP_IPS = ["192.168.255.249", "192.168.255.1"]

HTTPS_PORT = 8443
HTTP_PORT = 8008

USER_AGENT = "MiniRescue/1.0"


class SetupError(Exception):
    """Something went wrong talking to the speaker."""


def _ssl_contexts():
    """Contexts to try, most permissive last.

    Speaker firmware is old and uses a self-signed certificate with weak
    parameters. Modern OpenSSL refuses it by default, so we progressively
    lower the security level. This is safe here: we are talking to a device
    on its own isolated hotspot, and the only secret we send is already
    RSA-encrypted with the device's own key.
    """
    contexts = []
    for seclevel in (None, "DEFAULT@SECLEVEL=1", "ALL:@SECLEVEL=0"):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            ctx.minimum_version = ssl.TLSVersion.TLSv1
        except (ValueError, AttributeError):
            pass
        if seclevel:
            try:
                ctx.set_ciphers(seclevel)
            except ssl.SSLError:
                continue
        contexts.append(ctx)
    return contexts


def local_ip():
    """Best guess at this machine's address on the current network."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return None
    finally:
        sock.close()


def candidate_ips():
    """Addresses worth probing for the speaker while on its hotspot."""
    found = list(DEFAULT_SETUP_IPS)
    mine = local_ip()
    if mine:
        parts = mine.split(".")
        if len(parts) == 4:
            base = ".".join(parts[:3])
            for last in ("249", "1"):
                guess = "%s.%s" % (base, last)
                if guess not in found and guess != mine:
                    found.append(guess)
    return found


class Speaker:
    """A speaker reachable at a given address."""

    def __init__(self, host, port=HTTPS_PORT, use_tls=True, timeout=10.0):
        self.host = host
        self.port = port
        self.use_tls = use_tls
        self.timeout = timeout
        self._ssl_context = None

    def __repr__(self):
        return "<Speaker %s>" % self.base_url

    @property
    def base_url(self):
        scheme = "https" if self.use_tls else "http"
        return "%s://%s:%d" % (scheme, self.host, self.port)

    # -- plumbing ---------------------------------------------------------

    def _request(self, path, data=None, method=None):
        url = self.base_url + path
        body = None
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Connection": "close",
        }
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(
            url, data=body, headers=headers, method=method or ("POST" if data is not None else "GET")
        )

        attempts = _ssl_contexts() if self.use_tls else [None]
        if self._ssl_context is not None:
            attempts = [self._ssl_context]

        last_error = None
        for ctx in attempts:
            try:
                kwargs = {"timeout": self.timeout}
                if ctx is not None:
                    kwargs["context"] = ctx
                with urllib.request.urlopen(req, **kwargs) as resp:
                    raw = resp.read()
                if ctx is not None:
                    self._ssl_context = ctx  # remember what worked
                return self._decode(raw)
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", "replace")[:400]
                except Exception:
                    pass
                raise SetupError(
                    "The speaker rejected %s (HTTP %s). %s" % (path, exc.code, detail)
                )
            except (ssl.SSLError, urllib.error.URLError, OSError) as exc:
                last_error = exc
                continue

        raise SetupError("Could not reach %s: %s" % (url, last_error))

    @staticmethod
    def _decode(raw):
        if not raw:
            return {}
        text = raw.decode("utf-8", "replace").strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except ValueError:
            return {"_raw": text}

    # -- API calls --------------------------------------------------------

    def info(self, params=None, options="detail"):
        """GET /setup/eureka_info"""
        query = []
        if params:
            query.append("params=" + params)
        if options:
            query.append("options=" + options)
        path = "/setup/eureka_info"
        if query:
            path += "?" + "&".join(query)
        return self._request(path)

    def full_info(self):
        """Everything we can get, merged into one dict."""
        merged = {}
        try:
            merged.update(self.info())
        except SetupError:
            pass
        for extra in ("public_key", "device_info,name,build_info,net,wifi,version,sign,setup_state"):
            try:
                data = self.info(params=extra, options=None)
            except SetupError:
                continue
            if isinstance(data, dict):
                for key, value in data.items():
                    if key not in merged or not merged.get(key):
                        merged[key] = value
        if not merged:
            raise SetupError("The speaker answered, but sent no device information.")
        return merged

    def public_key(self, info=None):
        info = info or self.full_info()
        for container in (info, info.get("device_info") or {}):
            if isinstance(container, dict):
                key = container.get("public_key")
                if key:
                    return key
        return None

    def scan_wifi(self):
        """POST /setup/scan_wifi — kicks off a scan. Results come later."""
        return self._request("/setup/scan_wifi", data={})

    def scan_results(self):
        """GET /setup/scan_results"""
        result = self._request("/setup/scan_results")
        return result if isinstance(result, list) else []

    def connect_wifi(self, network, encrypted_password=None):
        """POST /setup/connect_wifi

        `network` is an entry straight out of scan_results.
        """
        payload = {
            "ssid": network.get("ssid"),
            "wpa_auth": network.get("wpa_auth", 7),
            "wpa_cipher": network.get("wpa_cipher", 4),
        }
        if network.get("bssid"):
            payload["bssid"] = network["bssid"]
        if network.get("signal_level") is not None:
            payload["signal_level"] = network["signal_level"]
        if network.get("wpa_id") is not None:
            payload["wpa_id"] = network["wpa_id"]
        if encrypted_password:
            payload["enc_passwd"] = encrypted_password
        return self._request("/setup/connect_wifi", data=payload)

    def save_wifi(self, keep_hotspot=True):
        """POST /setup/save_wifi — makes the credentials stick."""
        return self._request(
            "/setup/save_wifi",
            data={"keep_hotspot_until_connected": bool(keep_hotspot)},
        )

    def set_info(self, payload):
        """POST /setup/set_eureka_info — name, timezone, opt-ins."""
        return self._request("/setup/set_eureka_info", data=payload)

    def reboot(self):
        return self._request("/setup/reboot", data={"params": "now"})


def find_speaker(hosts=None, timeout=4.0, log=None):
    """Probe likely addresses and ports and return the first speaker found."""
    def note(message):
        if log:
            log(message)

    for host in (hosts or candidate_ips()):
        for port, use_tls in ((HTTPS_PORT, True), (HTTP_PORT, False)):
            speaker = Speaker(host, port=port, use_tls=use_tls, timeout=timeout)
            note("Trying %s ..." % speaker.base_url)
            try:
                info = speaker.info()
            except SetupError:
                continue
            if isinstance(info, dict) and info:
                note("Found a device at %s" % speaker.base_url)
                return speaker, info
    return None, None


# wpa_supplicant connection states, as reported in eureka_info.
WPA_STATES = {
    0: "disconnected",
    1: "wi-fi disabled",
    2: "inactive",
    3: "scanning",
    4: "authenticating",
    5: "associating",
    6: "associated",
    7: "exchanging keys (4-way handshake)",
    8: "exchanging group keys",
    9: "connected",
    10: "connected",
}

# States that mean the attempt has finished and failed, rather than still trying.
WPA_FAILED_STATES = {0, 1, 2}


def wpa_state_name(state):
    return WPA_STATES.get(state, "unknown state %s" % state)


def connection_status(speaker):
    """A small summary of whether the speaker has joined a network yet."""
    info = speaker.info()
    wifi = info.get("wifi") or {}
    net = info.get("net") or {}
    state = wifi.get("wpa_state", info.get("wpa_state"))
    return {
        "ssid": wifi.get("ssid") or info.get("ssid") or "",
        "wpa_state": state,
        "state_name": wpa_state_name(state),
        "configured": bool(wifi.get("wpa_configured", info.get("wpa_configured"))),
        "online": bool(net.get("online") or info.get("connected")),
        "connected": bool(net.get("online")) or (isinstance(state, int) and state >= 9),
        "setup_state": info.get("setup_state"),
    }


def describe(info):
    """Turn eureka_info into something a human can read."""
    device = info.get("device_info") or {}
    build = info.get("build_info") or {}
    wifi = info.get("wifi") or {}
    net = info.get("net") or {}

    lines = []

    def add(label, value):
        if value not in (None, "", {}, []):
            lines.append("  %-22s %s" % (label + ":", value))

    add("Name", info.get("name"))
    add("Model", device.get("model_name"))
    add("Hardware revision", device.get("hardware_rev"))
    add("Serial number", device.get("ssdp_udn") or device.get("uptime"))
    add("MAC address", device.get("mac_address"))
    add("Firmware", build.get("cast_build_revision") or info.get("build_version"))
    add("System build", build.get("system_build_number"))
    add("Cloud device ID", device.get("cloud_device_id"))
    add("Has public key", "yes" if (device.get("public_key") or info.get("public_key")) else "NO")
    add("Setup state", info.get("setup_state"))
    add("Currently on Wi-Fi", wifi.get("ssid"))
    state = wifi.get("wpa_state", info.get("wpa_state"))
    if state is not None:
        add("Wi-Fi state", "%s (%s)" % (state, wpa_state_name(state)))
    add("Signal", wifi.get("signal_level"))
    add("IP address", net.get("ip_address"))

    setup_state = info.get("setup_state")
    if isinstance(setup_state, int):
        meaning = {
            0: "brand new / not configured",
            10: "waiting to be set up",
            11: "Wi-Fi chosen, not saved",
            12: "Wi-Fi saved, not linked",
            60: "fully set up and linked to an account",
        }.get(setup_state)
        if meaning:
            lines.append("  %-22s %s" % ("What that means:", meaning))

    return "\n".join(lines) if lines else "  (the speaker sent no recognisable details)"

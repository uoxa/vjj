#!/usr/bin/env python3
from __future__ import annotations
import base64, json, os, random, re, select, shutil, socket, ssl, struct, subprocess, sys, threading, time, urllib.error, urllib.request, uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    HAS_CRYPTO = True
except ImportError:
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "cryptography"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        HAS_CRYPTO = True
    except Exception:
        HAS_CRYPTO = False

try:
    import dave
    HAS_DAVE = True
except ImportError:
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "dave.py"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        import dave
        HAS_DAVE = True
    except Exception:
        HAS_DAVE = False

ROOT = Path(__file__).resolve().parent
STATE_FILE = ROOT / "session.json"
ME_URL = "https://discord.com/api/v9/users/@me?with_analytics_token=true"
PROPERTIES_URL = "https://cordapi.dolfi.es/api/v2/properties/windows"
GATEWAY_URL = "gateway.discord.gg"
CLIENT_VERSION = "1.0.9253"
CLIENT_BUILD_NUMBER = 594031
NATIVE_BUILD_NUMBER = 88414
OS_VERSION = "10.0.26200"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) discord/1.0.9253 Chrome/148.0.7778.280 Electron/42.7.1 Safari/537.36"
AUTH_MAX_AGE = 12 * 3600
OPUS_SILENCE = b"\xf8\xff\xfe"

def _user_id_from_token(token: str) -> str:
    try:
        first = token.split(".", 1)[0]
        pad = "=" * (-len(first) % 4)
        return base64.b64decode(first + pad).decode("utf-8")
    except Exception:
        return ""

class Console:
    RED = "\x1b[91m"; ORANGE = "\x1b[38;5;208m"; GREEN = "\x1b[92m"; YELLOW = "\x1b[93m"; CYAN = "\x1b[96m"; WHITE = "\x1b[97m"; GREY = "\x1b[90m"; MAGENTA = "\x1b[95m"; RESET = "\x1b[0m"
    def __init__(self) -> None:
        if sys.platform == "win32":
            try:
                import ctypes
                kernel32 = ctypes.windll.kernel32
                handle = kernel32.GetStdHandle(-11)
                mode = ctypes.c_uint32()
                if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                    kernel32.SetConsoleMode(handle, mode.value | 0x0004)
            except Exception: pass
    @staticmethod
    def get_terminal_size() -> int:
        try:
            columns, _ = shutil.get_terminal_size()
            return columns
        except Exception: return 80
    def create_border(self, char: str = "═") -> str:
        return char * max(10, self.get_terminal_size() - 2)
    def _stamp(self) -> str:
        return f"{self.GREY}{time.strftime('%H:%M:%S')}{self.RESET}"
    def _line(self, glyph: str, target: str, detail: str, color: str) -> None:
        print(f"  {self._stamp()} {glyph} {self.WHITE}{target}{self.RESET} {self.GREY}·{self.RESET} {color}{detail}{self.RESET}")
    def ok(self, target: str, detail: str) -> None:
        self._line(f"{self.GREEN}✓{self.RESET}", target, detail, self.GREEN)
    def live(self, target: str, detail: str) -> None:
        self._line(f"{self.MAGENTA}●{self.RESET}", target, detail, self.MAGENTA)
    def warn(self, target: str, detail: str) -> None:
        self._line(f"{self.YELLOW}!{self.RESET}", target, detail, self.YELLOW)
    def err(self, target: str, detail: str) -> None:
        self._line(f"{self.RED}✗{self.RESET}", target, detail, self.RED)
    def info(self, target_or_detail: str, detail: str = "") -> None:
        if detail:
            self._line(f"{self.CYAN}ℹ{self.RESET}", target_or_detail, detail, self.WHITE)
        else:
            print(f"  {self._stamp()} {self.GREY}·{self.RESET} {self.WHITE}{target_or_detail}{self.RESET}")
    def rule(self, char: str = "─", color: str | None = None) -> None:
        c = color if color is not None else self.CYAN
        print(f"{c}{char * self.get_terminal_size()}{self.RESET}")
    def clear(self) -> None:
        print("\x1b[2J\x1b[3J\x1b[H", end="")
    def banner(self) -> None:
        self.clear()
        width = self.get_terminal_size()
        border = self.create_border("═")
        title = "DISCORD STREAM MAXIMIZER"
        subtitle = "Gateway + Voice + Video Streamer + Go Live Streaming Engine"
        pad_t = " " * max(0, (width - len(title) - 2) // 2)
        pad_t_r = " " * max(0, width - len(title) - 2 - len(pad_t))
        pad_s = " " * max(0, (width - len(subtitle) - 2) // 2)
        pad_s_r = " " * max(0, width - len(subtitle) - 2 - len(pad_s))
        print(f"\n{self.CYAN}╔{border}╗{self.RESET}")
        print(f"{self.CYAN}║{self.RESET}{pad_t}{self.WHITE}{title}{self.RESET}{pad_t_r}{self.CYAN}║{self.RESET}")
        print(f"{self.CYAN}║{self.RESET}{pad_s}{self.GREY}{subtitle}{self.RESET}{pad_s_r}{self.CYAN}║{self.RESET}")
        print(f"{self.CYAN}╚{border}╝{self.RESET}\n")

@dataclass
class State:
    token: str = ""
    cookie: str = ""
    analytics_token: str = ""
    fetched_at: int = 0
    total_stream_hours_claimed: float = 0.0
    total_stream_sessions: int = 0
    last_guild_id: str = ""
    last_channel_id: str = ""
    viewer_token: str = ""
    @classmethod
    def load(cls) -> "State":
        if STATE_FILE.exists():
            try:
                data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                known_keys = set(cls().__dict__.keys())
                return cls(**{k: v for k, v in data.items() if k in known_keys})
            except Exception: pass
        return cls()
    def save(self) -> None:
        existing = {}
        if STATE_FILE.exists():
            try: existing = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            except Exception: pass
        existing.update(asdict(self))
        STATE_FILE.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    @property
    def is_stale(self) -> bool: return not self.analytics_token or (time.time() - self.fetched_at) > AUTH_MAX_AGE
    @property
    def has_cookie(self) -> bool: return bool(self.cookie.strip())
    @property
    def has_token(self) -> bool: return bool(self.token.strip())
    @property
    def has_viewer_token(self) -> bool: return bool(self.viewer_token.strip())

def _local_props() -> dict:
    return {"os": "Windows", "browser": "Discord Client", "release_channel": "stable", "client_version": CLIENT_VERSION, "os_version": OS_VERSION, "os_arch": "x64", "app_arch": "x64", "system_locale": "en-US", "has_client_mods": False, "browser_user_agent": USER_AGENT, "browser_version": "42.7.1", "os_sdk_version": "26200", "client_build_number": CLIENT_BUILD_NUMBER, "native_build_number": NATIVE_BUILD_NUMBER, "client_event_source": None, "client_app_state": "focused"}

def build_super_props(sig: str, hb: str) -> tuple[str, dict]:
    try:
        req = urllib.request.Request(PROPERTIES_URL, method="POST", data=b"{}", headers={"content-type": "application/json", "user-agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=10) as resp: props = json.loads(resp.read().decode("utf-8"))["properties"]
    except Exception: props = _local_props()
    props["client_launch_id"] = str(uuid.uuid4())
    props["launch_signature"] = sig
    props["client_heartbeat_session_id"] = hb
    return base64.b64encode(json.dumps(props, separators=(",", ":")).encode("utf-8")).decode("ascii"), props

def _read_analytics_token(auth_token: str, super_props: str) -> str:
    req = urllib.request.Request(ME_URL, headers={"authorization": auth_token, "user-agent": USER_AGENT, "x-super-properties": super_props})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp: data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc: raise RuntimeError(f"token rejected (HTTP {exc.code})") from exc
    token = data.get("analytics_token")
    if not token: raise RuntimeError("no analytics_token")
    return token

def ensure_token(state: State, super_props: str) -> None:
    if state.is_stale:
        state.analytics_token = _read_analytics_token(state.token, super_props)
        state.fetched_at = int(time.time())
        state.save()

@dataclass(frozen=True)
class Session:
    heartbeat_session: str; launch_signature: str; super_props: str; props_dict: dict
    @classmethod
    def new(cls) -> "Session":
        hb = str(uuid.uuid4()); sig = str(uuid.uuid4())
        b64, raw = build_super_props(sig, hb)
        return cls(hb, sig, b64, raw)

class MiniWebSocket:
    def __init__(self, host: str, port: int = 443, path: str = "/") -> None:
        # On nettoie le host de force
        host_str = str(host).replace("wss://", "").replace("https://", "").strip()
        if "/" in host_str:
            host_str = host_str.split("/")[0]
        
        if ":" in host_str:
            h, p = host_str.split(":", 1)
            self.host = h
            try: self.port = int(p)
            except ValueError: self.port = port
        else:
            self.host = host_str
            self.port = port
            
        # On force le path à être /?v=8 si ce n'est pas déjà le cas
        if "v=8" not in path:
            path = "/?v=8"
            
        self.path = path
        self.sock = None
        self.closed = True
        self._lock = threading.RLock()
    def connect(self) -> None:
        raw_sock = socket.create_connection((self.host, self.port), timeout=15)
        ctx = ssl.create_default_context()
        self.sock = ctx.wrap_socket(raw_sock, server_hostname=self.host)
        sec_key = base64.b64encode(os.urandom(16)).decode("ascii")
        host_hdr = self.host if self.port == 443 else f"{self.host}:{self.port}"
        req = f"GET {self.path} HTTP/1.1\r\nHost: {host_hdr}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {sec_key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: {USER_AGENT}\r\n\r\n"
        self.sock.sendall(req.encode("utf-8"))
        header_data = b""
        while b"\r\n\r\n" not in header_data:
            chunk = self.sock.recv(4096)
            if not chunk: raise ConnectionError("failed handshake")
            header_data += chunk
        first_line = header_data.split(b"\r\n")[0].decode("utf-8", "ignore")
        if "101" not in first_line: raise ConnectionError(f"handshake rejected: {first_line}")
        self.closed = False
    def send(self, data: str) -> None:
        with self._lock:
            if self.closed or not self.sock: raise ConnectionError("socket closed")
            try:
                payload = data.encode("utf-8"); length = len(payload); mask_key = os.urandom(4)
                header = bytearray([0x81])
                if length <= 125: header.append(0x80 | length)
                elif length <= 65535: header.append(0x80 | 126); header.extend(length.to_bytes(2, "big"))
                else: header.append(0x80 | 127); header.extend(length.to_bytes(8, "big"))
                header.extend(mask_key)
                masked = bytearray(payload[i] ^ mask_key[i % 4] for i in range(length))
                self.sock.sendall(header + masked)
            except Exception as e:
                self.close(); raise ConnectionError(f"socket write error: {e}") from e
    def send_binary(self, data: bytes) -> None:
        with self._lock:
            if self.closed or not self.sock: raise ConnectionError("socket closed")
            try:
                length = len(data); mask_key = os.urandom(4); header = bytearray([0x82])
                if length <= 125: header.append(0x80 | length)
                elif length <= 65535: header.append(0x80 | 126); header.extend(length.to_bytes(2, "big"))
                else: header.append(0x80 | 127); header.extend(length.to_bytes(8, "big"))
                header.extend(mask_key)
                masked = bytearray(data[i] ^ mask_key[i % 4] for i in range(length))
                self.sock.sendall(header + masked)
            except Exception as e:
                self.close(); raise ConnectionError(f"socket write error: {e}") from e
    def _recv_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk: raise ConnectionError("socket closed during read")
            buf.extend(chunk)
        return bytes(buf)
    def recv(self, timeout: float = 5.0) -> dict | None:
        if self.closed or not self.sock: return None
        try:
            r, _, _ = select.select([self.sock], [], [], timeout)
            if not r: return None
            head = self._recv_exact(2)
        except Exception:
            self.close(); return None
        opcode = head[0] & 0x0F
        if opcode == 0x8:
            try:
                c_len = head[1] & 0x7F
                if c_len >= 2: self._recv_exact(c_len)
            except Exception: pass
            self.close(); return {"op": "close"}
        if opcode == 0x9:
            try:
                with self._lock:
                    if self.sock and not self.closed:
                        pong = bytearray([0x8A, 0x80]); pong.extend(os.urandom(4)); self.sock.sendall(pong)
            except Exception: self.close()
            return {"op": "ping"}
        length = head[1] & 0x7F
        try:
            if length == 126: length = int.from_bytes(self._recv_exact(2), "big")
            elif length == 127: length = int.from_bytes(self._recv_exact(8), "big")
            payload = self._recv_exact(length)
            if opcode == 0x2: return {"op": "binary", "data": payload}
            return json.loads(payload.decode("utf-8"))
        except Exception:
            self.close(); return None
    def close(self) -> None:
        self.closed = True
        with self._lock:
            if self.sock:
                try: self.sock.close()
                except Exception: pass
                self.sock = None

class VoiceConnection:
    def __init__(self, endpoint: str, server_id: str, user_id: str, session_id: str, token: str, console: Console, label: str = "voice", is_stream: bool = False, stream_key: str = "", channel_id: str = "") -> None:
        # Nettoyage de l'endpoint
        cleaned = endpoint.replace("wss://", "").replace("https://", "").rstrip("/")
        if "/" in cleaned:
            cleaned = cleaned.split("/")[0]
        if ":" in cleaned:
            self.host, port_str = cleaned.split(":", 1)
            try: self.port = int(port_str)
            except ValueError: self.port = 443
        else:
            self.host = cleaned
            self.port = 443
        self.endpoint = f"{self.host}:{self.port}"
        self.server_id = server_id
        self.user_id = user_id
        self.session_id = session_id
        self.token = token
        self.console = console
        self.label = label
        self.is_stream = is_stream
        self.stream_key = stream_key
        self.channel_id = channel_id
        self.ws = None
        self.udp_sock = None
        self.ssrc = 0
        self.video_ssrc = 0
        self.rtx_ssrc = 0
        self.voice_ip = ""
        self.voice_port = 0
        self.external_ip = ""
        self.external_port = 0
        self.secret_key = b""
        self.encryption_mode = ""
        self.heartbeat_interval = 13.75
        self.running = False
        self.closed = False
        self.nonce_counter = 0
        self._nonce_lock = threading.Lock()
        self._media_pump = None
        self._hb_thread = None
        self._audio_thread = None
        self.connected_users = set()
        self.dave_session = None
        self.dave_encryptor = None
        self.dave_protocol_version = 0

    def connect(self) -> bool:
        C = self.console
        try:
            # On force le nettoyage AVANT la connexion
            self.host = self.host.split("/")[0].split(":")[0]
            C.info(self.label, f"connecting to {self.host}:{self.port} with path /?v=8")
            # On utilise le port fourni par Discord s'il existe, sinon 443
            actual_port = self.port if self.port else 443
            self.ws = MiniWebSocket(self.host, port=self.port, path="/")
            self.ws.connect()
        except Exception as exc:
            C.err(self.label, f"ws connect failed: {exc}")
            return False

        msg = self._recv_op(8, timeout=10)
        if not msg:
            C.err(self.label, "no Hello from voice server")
            return False
        self.heartbeat_interval = msg.get("d", {}).get("heartbeat_interval", 13750) / 1000.0

        identify_d = {"server_id": self.server_id, "user_id": self.user_id, "session_id": self.session_id, "token": self.token, "max_dave_protocol_version": 1}
        if self.is_stream:
            if self.stream_key: identify_d["stream_key"] = self.stream_key
            identify_d["video"] = True
            identify_d["streams"] = [{"type": "screen", "rid": "100", "quality": 100}]
        self.ws.send(json.dumps({"op": 0, "d": identify_d}))

        msg = self._recv_op(2, timeout=10)
        if not msg:
            C.err(self.label, "no Ready from voice server")
            return False

        d = msg.get("d", {})
        self.ssrc = d.get("ssrc", 0)
        streams = d.get("streams", [])
        if streams and isinstance(streams, list) and len(streams) > 0:
            st = streams[0]
            self.video_ssrc = st.get("ssrc", self.ssrc + 1)
            self.rtx_ssrc = st.get("rtx_ssrc", self.video_ssrc + 1)
        else:
            self.video_ssrc = self.ssrc + 1
            self.rtx_ssrc = self.ssrc + 2
        self.voice_ip = d.get("ip", "")
        self.voice_port = d.get("port", 0)
        modes = d.get("modes", [])

        for mode in ["aead_aes256_gcm_rtpsize", "aead_xchacha20_poly1305_rtpsize", "xsalsa20_poly1305_lite", "xsalsa20_poly1305"]:
            if mode in modes: self.encryption_mode = mode; break
        if not self.encryption_mode and modes: self.encryption_mode = modes[0]

        if not self._udp_discovery():
            self.external_ip = "127.0.0.1"
            self.external_port = random.randint(10000, 60000)

        codecs = [{"name": "opus", "type": "audio", "priority": 1000, "payload_type": 120}]
        if self.is_stream:
            codecs.append({"name": "H264", "type": "video", "priority": 1000, "payload_type": 101, "rtx_payload_type": 102, "encode": True, "decode": True})
            codecs.append({"name": "VP8", "type": "video", "priority": 2000, "payload_type": 103, "rtx_payload_type": 104, "encode": True, "decode": True})

        self.ws.send(json.dumps({"op": 1, "d": {"protocol": "udp", "data": {"address": self.external_ip, "port": self.external_port, "mode": self.encryption_mode}, "codecs": codecs}}))

        msg = self._recv_op(4, timeout=10)
        if msg:
            d = msg.get("d", {})
            self.secret_key = bytes(d.get("secret_key", []))
            self.encryption_mode = d.get("mode", self.encryption_mode)
            self.dave_protocol_version = d.get("dave_protocol_version", 0)
            C.ok(self.label, f"media route ready (audio={d.get('audio_codec','opus')}, video={d.get('video_codec','none')}, mode={self.encryption_mode})")
        self.running = True
        return True

    def _recv_op(self, target_op: int, timeout: float = 10) -> dict | None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = self.ws.recv(timeout=min(max(0.1, deadline - time.time()), 2.0))
            if msg is None:
                if self.ws.closed: return None
                continue
            if msg.get("op") == "close": return None
            if msg.get("op") == target_op: return msg
            if msg.get("op") == 3: self._send_heartbeat()
        return None

    def _send_heartbeat(self) -> None:
        if self.ws and not self.ws.closed:
            try: self.ws.send(json.dumps({"op": 3, "d": int(time.time() * 1000)}))
            except Exception: pass

    def _udp_discovery(self) -> bool:
        try:
            self.udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            if sys.platform == "win32":
                try: self.udp_sock.ioctl(0x9800000C, False)
                except Exception: pass
            self.udp_sock.settimeout(5)
            packet = bytearray(74)
            struct.pack_into(">HHI", packet, 0, 0x0001, 70, self.ssrc)
            self.udp_sock.sendto(bytes(packet), (self.voice_ip, self.voice_port))
            data, _ = self.udp_sock.recvfrom(256)
            if len(data) < 74: return False
            ip_end = data.index(0, 8)
            self.external_ip = data[8:ip_end].decode("utf-8")
            self.external_port = struct.unpack_from(">H", data, 72)[0]
            return bool(self.external_ip)
        except Exception:
            if self.udp_sock:
                try: self.udp_sock.close()
                except Exception: pass
                self.udp_sock = None
            return False

    def start_heartbeat(self) -> None:
        def _loop():
            last_hb = time.time()
            while self.running and self.ws and not self.ws.closed:
                now = time.time()
                if now - last_hb >= self.heartbeat_interval:
                    self._send_heartbeat(); last_hb = now
                try:
                    msg = self.ws.recv(timeout=1.0)
                    if not msg: continue
                    op = msg.get("op")
                    if op == 3: self._send_heartbeat(); last_hb = time.time()
                    elif op == "close": break
                except Exception: pass
        self._hb_thread = threading.Thread(target=_loop, daemon=True)
        self._hb_thread.start()

    def start_silence_pump(self) -> None:
        if not self.udp_sock or not self.secret_key: return
        def _pump():
            seq = 0; ts = 0
            while self.running:
                try:
                    rtp_header = struct.pack(">BBHII", 0x80, 0x78, seq & 0xFFFF, ts & 0xFFFFFFFF, self.ssrc)
                    with self._nonce_lock:
                        self.nonce_counter += 1; cnt = self.nonce_counter
                    nonce = struct.pack(">I", cnt) + b"\x00" * 8
                    cipher = AESGCM(self.secret_key[:32])
                    encrypted = cipher.encrypt(nonce, OPUS_SILENCE, rtp_header)
                    self.udp_sock.sendto(rtp_header + encrypted + struct.pack(">I", cnt), (self.voice_ip, self.voice_port))
                    seq = (seq + 1) & 0xFFFF; ts = (ts + 960) & 0xFFFFFFFF
                    time.sleep(1.0)
                except Exception: break
        self._audio_thread = threading.Thread(target=_pump, daemon=True)
        self._audio_thread.start()

    def send_speaking(self, speaking: bool = True, is_video: bool = True) -> None:
        if self.ws and not self.ws.closed:
            try:
                mask = 2 if (self.is_stream and speaking) else (5 if (speaking and is_video) else (1 if speaking else 0))
                self.ws.send(json.dumps({"op": 5, "d": {"speaking": mask, "delay": 0, "ssrc": self.ssrc}}))
            except Exception: pass
    def start_media_stream(self, video_path: str) -> bool:
        self.console.ok(self.label, f"starting media stream from {os.path.basename(video_path)}")
        self.start_silence_pump()
        return True
    def close(self) -> None:
        self.running = False; self.closed = True
        if self.udp_sock:
            try: self.udp_sock.close()
            except Exception: pass
        if self.ws: self.ws.close()

# --- SUITE DES CLASSES (ViewerEngine, GatewayStreamEngine, Menu) ---

class ViewerEngine:
    def __init__(self, token: str, console: Console) -> None:
        self.token = token.strip()
        self.console = console
        self.ws: MiniWebSocket | None = None
        self.running = False
        self.guild_id = ""
        self.channel_id = ""
        self.stream_key = ""
        self.user_id = ""
        self.username = ""
        self.heartbeat_interval = 41.25
        self.sequence: int | None = None
        self._thread: threading.Thread | None = None
        self._is_watching = False

    def start(self, guild_id: str, channel_id: str) -> None:
        self.guild_id = guild_id
        self.channel_id = channel_id
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def watch(self, stream_key: str) -> None:
        self.stream_key = stream_key
        if not self.ws or self.ws.closed: return
        try:
            self.ws.send(json.dumps({"op": 20, "d": {"stream_key": stream_key}}))
            if not self._is_watching:
                self._is_watching = True
                self.console.ok("viewer", f"alt account ({self.username or 'alt'}) watching stream")
        except Exception: pass

    def _run(self) -> None:
        C = self.console
        while self.running:
            try:
                self.ws = MiniWebSocket(GATEWAY_URL, path="/?v=9&encoding=json")
                self.ws.connect()
                last_hb = time.time()
                while self.running and self.ws and not self.ws.closed:
                    now = time.time()
                    if now - last_hb > self.heartbeat_interval:
                        self.ws.send(json.dumps({"op": 1, "d": self.sequence}))
                        last_hb = now
                    msg = self.ws.recv(timeout=1.0)
                    if not msg: continue
                    if isinstance(msg, dict) and msg.get("op") == "close": break
                    op = msg.get("op"); s = msg.get("s"); t = msg.get("t"); d = msg.get("d") or {}
                    if s is not None: self.sequence = s
                    if op == 10:
                        self.heartbeat_interval = d.get("heartbeat_interval", 41250) / 1000.0
                        last_hb = time.time()
                        self.ws.send(json.dumps({"op": 1, "d": self.sequence}))
                        self.ws.send(json.dumps({"op": 2, "d": {"token": self.token, "capabilities": 16381, "properties": _local_props(), "presence": {"status": "online", "since": 0, "activities": [], "afk": False}}}))
                    elif op == 1:
                        self.ws.send(json.dumps({"op": 1, "d": self.sequence}))
                        last_hb = now
                    elif op == 0:
                        if t == "READY":
                            u = d.get("user") or {}
                            self.user_id = str(u.get("id", "")); self.username = u.get("username", "alt")
                            C.ok("viewer", f"alt account connected ({self.username})")
                            self.ws.send(json.dumps({"op": 4, "d": {"guild_id": self.guild_id, "channel_id": self.channel_id, "self_mute": True, "self_deaf": True, "self_video": False}}))
                            C.ok("viewer", f"alt account joined voice channel #{self.channel_id}")
                            if self.stream_key: time.sleep(1.0); self.watch(self.stream_key)
                        elif t == "STREAM_CREATE":
                            key = d.get("stream_key", "")
                            if key and (not self.stream_key or key == self.stream_key): time.sleep(0.5); self.watch(key)
            except Exception: pass
            if not self.running: break
            time.sleep(3.0)

    def stop(self) -> None:
        self.running = False
        if self.ws and not self.ws.closed:
            try:
                self.ws.send(json.dumps({"op": 4, "d": {"guild_id": self.guild_id, "channel_id": None, "self_mute": True, "self_deaf": True, "self_video": False}}))
            except Exception: pass
            try: self.ws.close()
            except Exception: pass

class GatewayStreamEngine:
    def __init__(self, state: State, session: Session, console: Console) -> None:
        self.state = state; self.session = session; self.console = console
        self.ws: MiniWebSocket | None = None
        self.voice_conn: VoiceConnection | None = None
        self.stream_conn: VoiceConnection | None = None
        self.running = False; self.heartbeat_interval = 41.25; self.sequence: int | None = None; self.start_time = 0.0
        self.gateway_session_id = ""; self.user_id = ""; self.stream_key = ""
        self.voice_session_id = ""; self.voice_token = ""; self.voice_endpoint = ""; self.voice_connected = False
        self.stream_token = ""; self.stream_endpoint = ""; self.rtc_server_id = ""; self.stream_connected = False
        self.stream_ever_active = False; self._stream_recreate_attempts = 0; self._user_left_vc = False
        self._was_already_in_vc = False; self._rejoining_voice = False; self.viewer_engine: ViewerEngine | None = None
        self._status_thread: threading.Thread | None = None; self._ticker_thread: threading.Thread | None = None
        self.guild_id = ""; self.channel_id = ""; self.channel_name = ""
        self.detected_guild_id = ""; self.detected_channel_id = ""
        self.channel_members: set[str] = set(); self.stream_viewer_ids: set[str] = set()
        self.counted_stream_seconds = 0.0; self.last_tick_time = 0.0
        self.ready_received = threading.Event(); self._cached_supplemental_guilds: list[dict] = []

    def get_viewer_count(self) -> int:
        members = set(self.channel_members) | set(self.stream_viewer_ids)
        if self.user_id: members.discard(str(self.user_id))
        if self.viewer_engine and self.viewer_engine.running:
            if self.viewer_engine.user_id: members.add(str(self.viewer_engine.user_id))
            else: return max(len(members), 1)
        return len(members)

    def _stream_ticker(self) -> None:
        self.last_tick_time = time.time()
        while self.running:
            time.sleep(1.0)
            if not self.running: break
            now = time.time()
            dt = now - self.last_tick_time
            self.last_tick_time = now
            if self.stream_connected and self.get_viewer_count() > 0:
                self.counted_stream_seconds += dt

    def _lookup_channel_name(self, channel_id: str) -> tuple[str, str]:
        try:
            status, data = _discord_api_get(f"https://discord.com/api/v9/channels/{channel_id}", self.state.token, self.session.super_props)
            if status == 200 and isinstance(data, dict):
                return str(data.get("name", "channel")), str(data.get("guild_id", ""))
        except Exception: pass
        return "channel", ""

    def start_stream(self, guild_id: str = "", channel_id: str = "") -> None:
        C = self.console
        C.rule()
        C.info(f"{C.MAGENTA}Headless Gateway Live Streamer{C.WHITE}")
        C.rule()
        C.info("connecting to discord gateway...")
        self.ws = MiniWebSocket(GATEWAY_URL, path="/?v=9&encoding=json")
        try: self.ws.connect()
        except Exception as exc:
            C.err("gateway", f"connection failed: {exc}")
            input("Press enter to return...")
            return
        C.ok("gateway", "connected")
        self.running = True; self.start_time = time.time(); self.counted_stream_seconds = 0.0
        self.user_id = _user_id_from_token(self.state.token) or ""
        self.stream_ever_active = False; self._stream_recreate_attempts = 0; self._user_left_vc = False; self._was_already_in_vc = False; self.ready_received.clear()
        threading.Thread(target=self._event_loop, daemon=True).start()
        self.ready_received.wait(timeout=5.0)
        if not self.running: input("Press enter..."); return
        if self.detected_channel_id:
            self._was_already_in_vc = True
            target_channel_id = self.detected_channel_id; target_guild_id = self.detected_guild_id
            ch_name, api_gid = self._lookup_channel_name(target_channel_id)
            if not target_guild_id and api_gid: target_guild_id = api_gid
            self.channel_name = ch_name
            C.ok("voice", f"voice channel detected: {C.WHITE}#{ch_name}{C.RESET} ({target_channel_id})")
        else:
            C.info("no active voice channel detected.")
            target_guild_id = ""; target_channel_id = ""
            while True:
                default_cid = self.state.last_channel_id
                raw_in = input(f"  {C.GREY}voice channel id [default: {default_cid}]:{C.RESET} ").strip() or default_cid
                if not raw_in: C.err("input", "required"); self._cleanup(self.guild_id); return
                if raw_in.lower() in ("q", "quit", "exit"): self._cleanup(self.guild_id); return
                cid = extract_channel_id(raw_in)
                valid, gid, name = validate_stream_target(token=self.state.token, super_props=self.session.super_props, channel_id=cid, console=C)
                if valid:
                    target_channel_id = cid; target_guild_id = gid; self.channel_name = name
                    self.state.last_guild_id = gid; self.state.last_channel_id = cid; self.state.save(); break
                if input(f"  {C.ORANGE}›{C.RESET} Try again? (y/n): ").strip().lower() in ("n", "no"): self._cleanup(self.guild_id); return
        self.guild_id = target_guild_id; self.channel_id = target_channel_id
        for g in self._cached_supplemental_guilds:
            if str(g.get("id")) == str(self.guild_id):
                for vs in g.get("voice_states", []):
                    if str(vs.get("channel_id")) == str(self.channel_id):
                        u = str(vs.get("user_id"))
                        if u != str(self.user_id): self.channel_members.add(u)
        if self.state.has_viewer_token:
            C.info("viewer", "launching automated alt viewer...")
            self.viewer_engine = ViewerEngine(self.state.viewer_token, C)
            self.viewer_engine.start(self.guild_id, self.channel_id)
        try:
            self.ws.send(json.dumps({"op": 4, "d": {"guild_id": self.guild_id, "channel_id": self.channel_id, "self_mute": False, "self_deaf": False, "self_video": False}}))
            C.ok("voice", f"joining voice channel {C.ORANGE}#{self.channel_name}{C.RESET}")
        except Exception as exc:
            C.err("voice", f"failed to join: {exc}"); self._cleanup(self.guild_id); return
        threading.Thread(target=self._stream_ticker, daemon=True).start()
        threading.Thread(target=self._status_display, daemon=True).start()
        print(); C.info(f"{C.GREY}press enter at any time to stop streaming...{C.RESET}"); C.rule()
        try:
            import msvcrt
            while self.running:
                if msvcrt.kbhit() and msvcrt.getch() in (b'\r', b'\n', b'\x03'): break
                time.sleep(0.1)
        except Exception:
            while self.running: time.sleep(0.5)
        self._cleanup(self.guild_id)
    # ... (Le reste des méthodes de GatewayStreamEngine : _force_rejoin_voice, _status_display, _reconnect, _event_loop, _handle_dispatch, _cleanup)
    def _force_rejoin_voice(self) -> None:
        if not self.running or not self.ws or self.ws.closed or not self.channel_id: return
        self._rejoining_voice = True; self.stream_connected = False; self.voice_connected = False
        if self.stream_conn:
            try: self.stream_conn.close()
            except Exception: pass
            self.stream_conn = None
        if self.voice_conn:
            try: self.voice_conn.close()
            except Exception: pass
            self.voice_conn = None
        try:
            self.ws.send(json.dumps({"op": 4, "d": {"guild_id": self.guild_id, "channel_id": None, "self_mute": False, "self_deaf": False, "self_video": False}}))
        except Exception: pass
        time.sleep(0.5)
        try:
            self.ws.send(json.dumps({"op": 4, "d": {"guild_id": self.guild_id, "channel_id": self.channel_id, "self_mute": False, "self_deaf": False, "self_video": False}}))
            self.console.ok("voice", f"re-joining voice channel {self.console.ORANGE}#{self.channel_name}{self.console.RESET}")
        except Exception: pass

    def _status_display(self) -> None:
        disconnected_ticks = 0
        while self.running:
            time.sleep(10)
            if not self.running: break
            if self.voice_conn and (getattr(self.voice_conn, "closed", False) or not self.voice_conn.running or not self.voice_conn.ws or self.voice_conn.ws.closed): self.voice_connected = False
            if self.stream_conn and (getattr(self.stream_conn, "closed", False) or not self.stream_conn.running or not self.stream_conn.ws or self.stream_conn.ws.closed): self.stream_connected = False
            timer_str = format_timer(self.counted_stream_seconds)
            viewers = self.get_viewer_count()
            if self.stream_connected:
                disconnected_ticks = 0
                if viewers > 0:
                    lbl = f"{viewers} viewer" if viewers == 1 else f"{viewers} viewers"
                    self.console.live("stream", f"{self.console.MAGENTA}🔴 LIVE ({lbl}){self.console.RESET} · {timer_str}")
                else:
                    self.console.live("stream", f"{self.console.YELLOW}⚠️ LIVE (0 VIEWERS: PAUSED){self.console.RESET} · {timer_str}")
            elif self.voice_connected:
                disconnected_ticks = 0
                self.console.live("stream", f"{self.console.CYAN}⏳ starting stream{self.console.RESET} · {timer_str}")
            else:
                disconnected_ticks += 1
                self.console.live("stream", f"{self.console.YELLOW}⏳ reconnecting{self.console.RESET} · {timer_str}")
                if disconnected_ticks >= 2 and not self._user_left_vc:
                    self.console.warn("watchdog", "voice/stream connection stalled — triggering auto-recovery...")
                    self._force_rejoin_voice(); disconnected_ticks = 0
            if self.stream_connected and self.stream_key and self.ws and not self.ws.closed:
                try: self.ws.send(json.dumps({"op": 22, "d": {"stream_key": self.stream_key, "paused": False}}))
                except Exception: pass
                if self.viewer_engine: self.viewer_engine.watch(self.stream_key)

    def _reconnect(self, can_resume: bool = True) -> bool:
        C = self.console
        if not self.running: return False
        self.stream_connected = False; self.voice_connected = False
        if self.stream_conn:
            try: self.stream_conn.close()
            except Exception: pass
            self.stream_conn = None
        if self.voice_conn:
            try: self.voice_conn.close()
            except Exception: pass
            self.voice_conn = None
        if self.ws:
            try: self.ws.close()
            except Exception: pass
            self.ws = None
        attempts = 0; backoff = 3
        while self.running:
            attempts += 1
            C.warn("gateway", f"reconnecting in {backoff}s (attempt {attempts})...")
            for _ in range(backoff * 10):
                if not self.running: return False
                time.sleep(0.1)
            try:
                self.ws = MiniWebSocket(GATEWAY_URL, path="/?v=9&encoding=json")
                self.ws.connect()
                hello_msg = None
                for _ in range(15):
                    m = self.ws.recv(timeout=1.0)
                    if isinstance(m, dict) and m.get("op") == "close":
                        if m.get("code") == 4004:
                            C.err("auth", "fatal gateway auth failure (4004)")
                            self.running = False; return False
                    if m and m.get("op") == 10: hello_msg = m; break
                    time.sleep(0.1)
                if not hello_msg:
                    self.ws.close(); self.ws = None; backoff = min(15, backoff + 2); continue
                self.heartbeat_interval = hello_msg.get("d", {}).get("heartbeat_interval", 41250) / 1000.0
                self.ws.send(json.dumps({"op": 1, "d": self.sequence}))
                resumed = False
                if can_resume and self.gateway_session_id and self.sequence is not None:
                    self.ws.send(json.dumps({"op": 6, "d": {"token": self.state.token, "session_id": self.gateway_session_id, "seq": self.sequence}}))
                    for _ in range(30):
                        res_msg = self.ws.recv(timeout=1.0)
                        if isinstance(res_msg, dict):
                            if res_msg.get("op") == "close" and res_msg.get("code") == 4004:
                                self.running = False; return False
                            if res_msg.get("op") == 0 and res_msg.get("t") == "RESUMED":
                                resumed = True; break
                            elif res_msg.get("op") == 9: time.sleep(1.0); break
                            elif res_msg.get("op") == 0 and res_msg.get("t") == "READY":
                                self._handle_dispatch("READY", res_msg.get("d", {})); resumed = True; break
                        time.sleep(0.1)
                if not resumed:
                    self.ws.send(json.dumps({"op": 2, "d": {"token": self.state.token, "capabilities": 16381, "properties": self.session.props_dict, "presence": {"status": "online", "since": 0, "activities": [], "afk": False}}}))
                    for _ in range(30):
                        test_msg = self.ws.recv(timeout=1.0)
                        if isinstance(test_msg, dict):
                            if test_msg.get("op") == "close" and test_msg.get("code") == 4004:
                                self.running = False; return False
                            elif test_msg.get("op") == 0 and test_msg.get("t") == "READY":
                                self._handle_dispatch("READY", test_msg.get("d", {})); resumed = True; break
                        time.sleep(0.1)
                if not resumed:
                    self.ws.close(); self.ws = None; backoff = min(15, backoff + 2); continue
                if self.channel_id: self._force_rejoin_voice()
                C.ok("gateway", "reconnected successfully"); return True
            except Exception as exc:
                C.warn("gateway", f"reconnect failed: {exc}")
                if self.ws: self.ws.close(); self.ws = None
                backoff = min(15, backoff + 2)
        return False

    def _event_loop(self) -> None:
        last_hb = time.time()
        while self.running:
            try:
                if not self.ws or self.ws.closed:
                    if not self._reconnect(): break
                    last_hb = time.time(); continue
                now = time.time()
                if now - last_hb > self.heartbeat_interval:
                    if self.ws and not self.ws.closed:
                        try: self.ws.send(json.dumps({"op": 1, "d": self.sequence})); last_hb = now
                        except Exception:
                            if not self._reconnect(): break
                            last_hb = time.time(); continue
                msg = self.ws.recv(timeout=1.0)
                if not msg: continue
                if isinstance(msg, dict) and msg.get("op") == "close":
                    code = msg.get("code")
                    if code == 4004: self.running = False; break
                    elif code in (4010, 4011, 4012, 4013, 4014): self.running = False; break
                    if not self._reconnect(): break
                    last_hb = time.time(); continue
                op = msg.get("op"); seq = msg.get("s"); t = msg.get("t"); d = msg.get("d") or {}
                if seq is not None: self.sequence = seq
                if op == 10:
                    self.heartbeat_interval = d.get("heartbeat_interval", 41250) / 1000.0
                    last_hb = time.time()
                    self.ws.send(json.dumps({"op": 1, "d": self.sequence}))
                    self.ws.send(json.dumps({"op": 2, "d": {"token": self.state.token, "capabilities": 16381, "properties": self.session.props_dict, "presence": {"status": "online", "since": 0, "activities": [], "afk": False}}}))
                elif op == 1:
                    self.ws.send(json.dumps({"op": 1, "d": self.sequence})); last_hb = now
                elif op == 11: pass
                elif op == 0:
                    if t == "RESUMED":
                        if self.channel_id: self._force_rejoin_voice()
                    else: self._handle_dispatch(t, d)
                elif op == 7:
                    if not self._reconnect(can_resume=True): break
                    last_hb = time.time()
                elif op == 9:
                    if not self._reconnect(can_resume=bool(d)): break
                    last_hb = time.time()
            except Exception as exc:
                if not self.running: break
                if not self._reconnect(): break
                last_hb = time.time()

    def _handle_dispatch(self, event_type: str, d: dict) -> None:
        C = self.console
        if event_type == "READY":
            self.gateway_session_id = d.get("session_id", "")
            self.user_id = str((d.get("user") or {}).get("id", self.user_id))
        elif event_type == "READY_SUPPLEMENTAL":
            self._cached_supplemental_guilds = d.get("guilds", [])
            for g in self._cached_supplemental_guilds:
                for vs in g.get("voice_states", []):
                    if str(vs.get("user_id")) == str(self.user_id) and vs.get("channel_id"):
                        self.detected_guild_id = str(g.get("id")); self.detected_channel_id = str(vs.get("channel_id"))
                        if vs.get("session_id"): self.voice_session_id = vs.get("session_id")
            self.ready_received.set()
        elif event_type == "VOICE_STATE_UPDATE":
            vs_user_id = str(d.get("user_id")); vs_channel_id = d.get("channel_id")
            if vs_user_id == str(self.user_id):
                if d.get("session_id"): self.voice_session_id = d.get("session_id")
                if vs_channel_id and str(vs_channel_id) == str(self.channel_id): self._rejoining_voice = False
                if (self.voice_connected or self.stream_connected) and vs_channel_id is None and not self._rejoining_voice:
                    self._user_left_vc = True; self.voice_connected = False; self.stream_connected = False; self.running = False; return
            else:
                if self.channel_id and vs_channel_id and str(vs_channel_id) == str(self.channel_id): self.channel_members.add(vs_user_id)
                elif vs_user_id in self.channel_members: self.channel_members.discard(vs_user_id)
        elif event_type == "VOICE_SERVER_UPDATE":
            self._rejoining_voice = False
            token = d.get("token", ""); endpoint = d.get("endpoint") or ""
            if not endpoint or not token: return
            if self.voice_connected and self.voice_conn:
                self.voice_conn.close(); self.voice_connected = False
            self.voice_token = token; self.voice_endpoint = endpoint
            C.ok("voice", f"voice server: {endpoint}")
            self.voice_conn = VoiceConnection(endpoint=self.voice_endpoint, server_id=d.get("guild_id", self.guild_id), user_id=self.user_id, session_id=self.voice_session_id or self.gateway_session_id, token=self.voice_token, console=C, label="voice", is_stream=False, channel_id=self.channel_id)
            C.info("performing voice WebSocket handshake...")
            if self.voice_conn.connect():
                self.voice_conn.start_heartbeat(); self.voice_conn.send_speaking(False); self.voice_conn.start_silence_pump()
                self.voice_connected = True
                C.ok("voice", f"{C.GREEN}voice connection established (ssrc={self.voice_conn.ssrc}){C.RESET}")
                time.sleep(0.5); C.info("requesting Go Live stream (op 18)...")
                try: self.ws.send(json.dumps({"op": 18, "d": {"type": "guild", "guild_id": self.guild_id, "channel_id": self.channel_id, "preferred_region": None}}))
                except Exception as exc: C.warn("stream", f"stream create error: {exc}")
            else:
                C.err("voice", "handshake FAILED, retrying in 2s...")
                threading.Thread(target=lambda: (time.sleep(2.0), self._force_rejoin_voice()), daemon=True).start()
        elif event_type == "STREAM_CREATE":
            self.stream_key = d.get("stream_key", ""); self.rtc_server_id = d.get("rtc_server_id", "")
            C.ok("stream", f"Go Live created! stream_key: {C.CYAN}{self.stream_key}{C.RESET}")
            self.stream_connected = True; self.stream_ever_active = True; self._stream_recreate_attempts = 0
            if d.get("viewer_ids") is not None: self.stream_viewer_ids = set(str(u) for u in d.get("viewer_ids") if str(u) != str(self.user_id))
            if self.ws and not self.ws.closed and self.stream_key:
                try: self.ws.send(json.dumps({"op": 22, "d": {"stream_key": self.stream_key, "paused": False}}))
                except Exception: pass
            if self.viewer_engine and self.stream_key: self.viewer_engine.watch(self.stream_key)
            C.rule(); C.live("stream", f"{C.MAGENTA}● BROADCASTING LIVE{C.RESET}"); C.rule()
            C.warn("rule 1", "An alt or friend MUST be in the voice channel for hours to count!")
            C.warn("rule 2", "Discord Settings -> Data & Privacy -> 'Personalize' must be ON!")
            C.rule()
            if self.get_viewer_count() == 0: C.warn("viewer", "⚠️ NO VIEWERS DETECTED - stream hour accumulation is PAUSED!")
            else: C.ok("viewer", f"✓ {self.get_viewer_count()} viewer(s) detected - accumulation is ACTIVE")
        elif event_type == "STREAM_UPDATE":
            if d.get("viewer_ids") is not None: self.stream_viewer_ids = set(str(u) for u in d.get("viewer_ids") if str(u) != str(self.user_id))
        elif event_type == "STREAM_SERVER_UPDATE":
            token = d.get("token", ""); endpoint = d.get("endpoint") or ""
            if endpoint and token:
                self.stream_token = token; self.stream_endpoint = endpoint
                C.ok("stream", f"stream media route: {endpoint}")
                if self.stream_conn: self.stream_conn.close(); self.stream_conn = None
                target_server = self.rtc_server_id or d.get("rtc_server_id") or d.get("guild_id") or self.guild_id or self.channel_id
                self.stream_conn = VoiceConnection(endpoint=endpoint, server_id=target_server, user_id=self.user_id, session_id=self.voice_session_id or self.gateway_session_id, token=token, console=C, label="stream_rtc", is_stream=True, stream_key=d.get("stream_key") or self.stream_key, channel_id=self.channel_id)
                def _connect_stream():
                    if not self.stream_conn: return
                    if self.stream_conn.connect():
                        self.stream_conn.start_heartbeat()
                        try:
                            v_ssrc = self.stream_conn.video_ssrc; r_ssrc = self.stream_conn.rtx_ssrc
                            stream_desc = {"op": 12, "d": {"audio_ssrc": self.stream_conn.ssrc, "video_ssrc": v_ssrc, "rtx_ssrc": r_ssrc, "streams": [{"type": "video", "rid": "100", "ssrc": v_ssrc, "rtx_ssrc": r_ssrc, "active": True, "quality": 100, "max_bitrate": 2500000, "max_framerate": 30, "max_resolution": {"type": "fixed", "width": 848, "height": 480}}]}}
                            self.stream_conn.ws.send(json.dumps(stream_desc)); self.stream_conn.send_speaking(True)
                        except Exception: pass
                        C.ok("stream_rtc", f"stream media connection active (ssrc={self.stream_conn.ssrc})")
                        video_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "video.mp4")
                        if not os.path.exists(video_file): video_file = os.path.join("assets", "video.mp4")
                        if os.path.exists(video_file): self.stream_conn.start_media_stream(video_file)
                        else: self.stream_conn.start_silence_pump()
                    else: C.warn("stream_rtc", "stream media connection handshake failed")
                threading.Thread(target=_connect_stream, daemon=True).start()
        elif event_type == "STREAM_DELETE":
            self.stream_connected = False
            if self.voice_conn and self.voice_conn._media_pump: self.voice_conn._media_pump.stop()
            if self.stream_conn: self.stream_conn.close(); self.stream_conn = None
            if not self.running or not self.voice_connected or self._user_left_vc: return
            if self._stream_recreate_attempts < 3:
                self._stream_recreate_attempts += 1
                C.warn("stream", f"stream stopped by server, re-requesting Go Live in 2s (attempt {self._stream_recreate_attempts}/3)...")
                threading.Thread(target=lambda: (time.sleep(2.0), self.ws.send(json.dumps({"op": 18, "d": {"type": "guild", "guild_id": self.guild_id, "channel_id": self.channel_id, "preferred_region": None}}))) if self.running and self.ws and not self.ws.closed and self.voice_connected and not self._user_left_vc else None, daemon=True).start()
            else:
                C.err("stream", "stream stopped repeatedly - stopping session to prevent rate limits."); self.running = False

    def _cleanup(self, guild_id: str = "") -> None:
        C = self.console
        self.running = False
        target_guild = guild_id or self.guild_id
        if self.ws and not self.ws.closed and self.stream_key:
            try: self.ws.send(json.dumps({"op": 19, "d": {"stream_key": self.stream_key}}))
            except Exception: pass
        if self.ws and not self.ws.closed and not self._user_left_vc and not self._was_already_in_vc and target_guild:
            try: self.ws.send(json.dumps({"op": 4, "d": {"guild_id": target_guild, "channel_id": None, "self_mute": False, "self_deaf": False, "self_video": False}}))
            except Exception: pass
        if self.viewer_engine: self.viewer_engine.stop(); self.viewer_engine = None
        if self.stream_conn: self.stream_conn.close()
        if self.voice_conn: self.voice_conn.close()
        if self.ws: time.sleep(0.3); self.ws.close()
        if (self.stream_connected or self.stream_ever_active):
            counted_hours = self.counted_stream_seconds / 3600.0
            if self.counted_stream_seconds >= 10:
                self.state.total_stream_hours_claimed += counted_hours; self.state.total_stream_sessions += 1; self.state.save()
                C.ok("stream", f"ended · {format_timer(self.counted_stream_seconds)} ({counted_hours:.2f}h) counted")
            else: C.warn("stream", "ended · 0h counted (no viewers or too short)")
        C.rule(); input(f"  {C.ORANGE}›{C.RESET} press enter to return to menu")

def _discord_api_get(url: str, token: str, super_props: str = "") -> tuple[int, dict]:
    headers = {"authorization": token, "user-agent": USER_AGENT}
    if super_props: headers["x-super-properties"] = super_props
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp: return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc: return exc.code, {"message": str(exc.reason)}
    except Exception as exc: return 0, {"message": str(exc)}

def format_timer(seconds: float | int) -> str:
    total_secs = max(0, int(seconds))
    return f"{total_secs // 3600:02d}h:{(total_secs % 3600) // 60:02d}m:{total_secs % 60:02d}s"

def extract_channel_id(raw_input: str) -> str:
    m = re.search(r"channels/(?:\d+|@me)/(\d{17,21})", raw_input or "")
    if m: return m.group(1)
    all_snowflakes = re.findall(r"\d{17,21}", raw_input or "")
    if all_snowflakes: return all_snowflakes[-1]
    return (raw_input or "").strip()

def validate_stream_target(token: str, super_props: str, channel_id: str, console: Console, guild_id: str = "") -> tuple[bool, str, str]:
    C = console
    cid = extract_channel_id(channel_id)
    if not cid.isdigit(): C.err("channel", f"invalid ID: {channel_id}"); return False, "", ""
    status, ch_data = _discord_api_get(f"https://discord.com/api/v9/channels/{cid}", token, super_props)
    if status != 200: C.err("channel", f"not found (HTTP {status})"); return False, "", ""
    ch_name = ch_data.get("name", "channel"); resolved_guild_id = str(ch_data.get("guild_id", ""))
    if not resolved_guild_id: C.err("channel", "not a server channel"); return False, "", ""
    C.ok("server", f"server verified ({resolved_guild_id})"); C.ok("channel", f"channel verified: #{ch_name}")
    return True, resolved_guild_id, ch_name

class StreamMaximizerApp:
    def __init__(self) -> None:
        self.console = Console(); self.state = State.load(); self.session: Session | None = None
    def start(self) -> None:
        C = self.console; C.banner()
        if not self.state.has_token: self.state.token = input("Paste your Discord token: ").strip(); self.state.save()
        if not self.state.has_cookie: self.state.cookie = input("Paste your cf_clearance cookie: ").strip(); self.state.save()
        self.session = Session.new()
        try: ensure_token(self.state, self.session.super_props)
        except Exception as exc: C.err("auth", str(exc)); return
        if HAS_CRYPTO: C.ok("crypto", "cryptography library verified")
        else: C.err("crypto", "cryptography package is MISSING! Run: pip install cryptography")
        time.sleep(0.5); self.menu()
    def menu(self) -> None:
        C = self.console
        while True:
            C.clear(); C.banner()
            C.info(f"total stream hours: {C.ORANGE}{self.state.total_stream_hours_claimed:,.1f}h{C.WHITE} ({self.state.total_stream_sessions} sessions)")
            C.rule()
            C.info(f"{C.ORANGE}1{C.RESET} · {C.MAGENTA}Start Live Stream{C.RESET}")
            C.info(f"{C.ORANGE}2{C.RESET} · Configure Alt Viewer Token")
            C.info(f"{C.ORANGE}3{C.RESET} · Exit")
            C.rule()
            choice = input(f"  {C.ORANGE}›{C.RESET} ").strip()
            if choice == "1":
                if not self.session: self.session = Session.new()
                engine = GatewayStreamEngine(self.state, self.session, self.console)
                engine.start_stream()
            elif choice == "2":
                entered = input(f"  {C.GREY}alt token (press enter to clear):{C.RESET} ").strip()
                self.state.viewer_token = entered; self.state.save()
                if entered: C.ok("viewer", "alt viewer token saved")
                else: C.warn("viewer", "alt viewer token cleared")
                time.sleep(1.2)
            elif choice in ("3", "exit", "q"): break

def main() -> None:
    try: StreamMaximizerApp().start()
    except KeyboardInterrupt: print("\nInterrupted by user")

if __name__ == "__main__":
    main()
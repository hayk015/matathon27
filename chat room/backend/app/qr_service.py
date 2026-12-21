import io
import socket
from pathlib import Path
import qrcode
from .config import BASE_DIR, settings


def detect_lan_ip() -> str:
    """Detect the primary LAN IPv4 address of this machine."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1.0)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except Exception:
        pass

    try:
        hostname = socket.gethostname()
        _, _, ips = socket.gethostbyname_ex(hostname)
        for ip in ips:
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                return ip
    except Exception:
        pass

    return "127.0.0.1"


class QRService:
    """Manages LAN/Public URLs and generates QR codes dynamically."""

    def __init__(self) -> None:
        self.lan_ip: str = detect_lan_ip()
        self._public_url: str = settings.PUBLIC_URL
        self._tunnel_file: Path = BASE_DIR / ".tunnel_url"
        self._status_file: Path = BASE_DIR / ".tunnel_status"

    def refresh_lan_ip(self) -> str:
        self.lan_ip = detect_lan_ip()
        return self.lan_ip

    def get_localhost_url(self) -> str:
        return f"http://127.0.0.1:{settings.PORT}"

    def get_lan_url(self) -> str:
        return f"http://{self.lan_ip}:{settings.PORT}"

    def get_tunnel_status(self) -> str:
        if self._public_url:
            return "verified"
        if self._status_file.exists():
            try:
                val = self._status_file.read_text(encoding="utf-8").strip()
                if val:
                    return val
            except Exception:
                pass
        if self.get_public_url():
            return "verified"
        return "offline"

    def get_public_url(self) -> str:
        if self._public_url:
            return self._public_url
        if self._tunnel_file.exists():
            try:
                url = self._tunnel_file.read_text(encoding="utf-8").strip().rstrip("/")
                if url.startswith("http"):
                    return url
            except Exception:
                pass
        return ""

    def set_public_url(self, url: str) -> None:
        cleaned = url.strip().rstrip("/")
        self._public_url = cleaned
        if cleaned:
            try:
                self._tunnel_file.write_text(cleaned, encoding="utf-8")
            except Exception:
                pass
        elif self._tunnel_file.exists():
            try:
                self._tunnel_file.unlink()
            except Exception:
                pass

    def get_share_url(self) -> str:
        """Return the best URL for external/mobile users (public URL if available, else LAN URL)."""
        pub = self.get_public_url()
        if pub:
            return pub
        return self.get_lan_url()

    def generate_qr_png(self, url: str | None = None) -> bytes:
        target = url or self.get_share_url()
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=3,
        )
        qr.add_data(target)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#111827", back_color="#FFFFFF")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def generate_ascii_qr(self, url: str | None = None) -> str:
        target = url or self.get_share_url()
        qr = qrcode.QRCode(border=2)
        qr.add_data(target)
        qr.make(fit=True)
        buf = io.StringIO()
        qr.print_ascii(out=buf, invert=True)
        return buf.getvalue()


qr_service = QRService()

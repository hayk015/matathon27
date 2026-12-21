import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    APP_NAME: str = os.getenv("APP_NAME", "NetPulse Group Chat")
    ROOM_ID: str = "main"
    ROOM_NAME: str = os.getenv("ROOM_NAME", "Main Network Room")
    ROOM_DESCRIPTION: str = os.getenv(
        "ROOM_DESCRIPTION",
        "Real-time multi-user group chat across LAN, Wi-Fi, and mobile networks.",
    )

    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    PUBLIC_URL: str = os.getenv("PUBLIC_URL", "").strip().rstrip("/")

    ADMIN_USERNAME: str = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "ChangeMe123!")
    ADMIN_PASSWORD_HASH: str = os.getenv("ADMIN_PASSWORD_HASH", "")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "") or secrets.token_hex(32)

    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'chat_data.db'}")
    UPLOAD_DIR: Path = BASE_DIR / "uploads"
    FRONTEND_DIST_DIR: Path = BASE_DIR / "frontend" / "dist"

    MAX_MESSAGE_LENGTH: int = int(os.getenv("MAX_MESSAGE_LENGTH", "2000"))
    MAX_FILE_SIZE_BYTES: int = int(os.getenv("MAX_FILE_SIZE_MB", "10")) * 1024 * 1024
    RATE_LIMIT_MESSAGES_PER_10S: int = int(os.getenv("RATE_LIMIT_MESSAGES_PER_10S", "25"))

    ALLOWED_ORIGINS_RAW: str = os.getenv("ALLOWED_ORIGINS", "*")

    # Optional RECON AI Telemetry Integration (non-blocking; chat works independently if AI is offline)
    RECON_AI_ENABLED: bool = os.getenv("RECON_AI_ENABLED", "true").lower() in ("1", "true", "yes", "on")
    RECON_AI_URL: str = os.getenv("RECON_AI_URL", "http://127.0.0.1:8001").strip().rstrip("/")
    RECON_AI_API_KEY: str = os.getenv("RECON_AI_API_KEY", "recon-agent-operator-key")
    RECON_CLIENT_ID: str = os.getenv("RECON_CLIENT_ID", "netpulse-chat-room")
    RECON_PUSH_INTERVAL_SEC: float = float(os.getenv("RECON_PUSH_INTERVAL_SEC", "2.0"))
    RECON_LAN_DISCOVERY_PORT: int = int(os.getenv("RECON_LAN_DISCOVERY_PORT", "39810"))

    ALLOWED_EXTENSIONS: set[str] = {
        ".png", ".jpg", ".jpeg", ".gif", ".webp",
        ".pdf", ".txt", ".csv", ".json", ".md",
        ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".zip", ".mp3", ".wav", ".ogg", ".mp4", ".webm",
    }
    IMAGE_EXTENSIONS: set[str] = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


settings = Settings()
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

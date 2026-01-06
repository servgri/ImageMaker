import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
OUTPUT_DIR = DATA_DIR / "outputs"

DEFAULT_HF_MODELS = {
    "t2i": "black-forest-labs/FLUX.1-schnell",
    "edit": "Qwen/Qwen-Image-Edit",
    "inpaint": "Qwen/Qwen-Image-Edit",
    "upscale": "stabilityai/stable-diffusion-x4-upscaler",
    "bg": "briaai/RMBG-1.4",
    "edit_space": "multimodalart/Qwen-Image-Edit-Fast",
    "inpaint_space": "multimodalart/Qwen-Image-Edit-Fast",
    "bg_space": "not-lain/background-removal",
    "i23d_space": "hysts/TripoSR",
}

DEFAULT_OPENROUTER_MODELS = {
    "t2i": "google/gemini-2.5-flash-image",
    "edit": "google/gemini-2.5-flash-image",
}


logger = logging.getLogger(__name__)


def _secret_key() -> str:
    value = (os.getenv("SECRET_KEY") or "").strip()
    if value and value not in {"change-me-in-production", "dev-secret-key"}:
        return value
    logger.warning("SECRET_KEY is not set; using an ephemeral key for this process")
    return secrets.token_hex(32)


class Config:
    SECRET_KEY = _secret_key()
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{DATA_DIR / 'imagestudio.db'}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = str(UPLOAD_DIR)
    OUTPUT_FOLDER = str(OUTPUT_DIR)
    MAX_CONTENT_LENGTH = 32 * 1024 * 1024
    APP_PORT = int(os.getenv("APP_PORT", "5055"))
    APP_HOST = os.getenv("APP_HOST", "127.0.0.1")

    # auto | openrouter | huggingface
    IMAGE_BACKEND = os.getenv("IMAGE_BACKEND", "auto").strip().lower()

    OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
    OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    OPENROUTER_HTTP_REFERER = os.getenv("OPENROUTER_HTTP_REFERER", "http://127.0.0.1:5055")
    OPENROUTER_APP_NAME = os.getenv("OPENROUTER_APP_NAME", "ImageStudio")
    OPENROUTER_TIMEOUT = float(os.getenv("OPENROUTER_TIMEOUT", "180"))
    OPENROUTER_T2I_MODEL = os.getenv("OPENROUTER_T2I_MODEL", DEFAULT_OPENROUTER_MODELS["t2i"])
    OPENROUTER_EDIT_MODEL = os.getenv("OPENROUTER_EDIT_MODEL", DEFAULT_OPENROUTER_MODELS["edit"])

    HF_TOKEN = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_API_KEY") or os.getenv("HUGGING_FACE_HUB_TOKEN")
    HF_PROVIDER = os.getenv("HF_PROVIDER", "auto")
    HF_HOME = os.getenv("HF_HOME", str(BASE_DIR / ".cache" / "huggingface"))

    MODEL_T2I = os.getenv("MODEL_T2I", DEFAULT_HF_MODELS["t2i"])
    MODEL_EDIT = os.getenv("MODEL_EDIT", DEFAULT_HF_MODELS["edit"])
    MODEL_INPAINT = os.getenv("MODEL_INPAINT", DEFAULT_HF_MODELS["inpaint"])
    MODEL_UPSCALE = os.getenv("MODEL_UPSCALE", DEFAULT_HF_MODELS["upscale"])
    MODEL_BG = os.getenv("MODEL_BG", DEFAULT_HF_MODELS["bg"])
    MODEL_EDIT_SPACE = os.getenv("MODEL_EDIT_SPACE", DEFAULT_HF_MODELS["edit_space"])
    MODEL_INPAINT_SPACE = os.getenv("MODEL_INPAINT_SPACE", DEFAULT_HF_MODELS["inpaint_space"])
    MODEL_BG_SPACE = os.getenv("MODEL_BG_SPACE", DEFAULT_HF_MODELS["bg_space"])
    MODEL_I23D_SPACE = os.getenv("MODEL_I23D_SPACE", DEFAULT_HF_MODELS["i23d_space"])
    MODEL_I23D_ENDPOINT = os.getenv("MODEL_I23D_ENDPOINT", "")

    BLENDER_PATH = os.getenv("BLENDER_PATH", "")
    MAX_WORKERS = int(os.getenv("MAX_WORKERS", "1"))
    GUNICORN_TIMEOUT = int(os.getenv("GUNICORN_TIMEOUT", "600"))

    @classmethod
    def resolved_backend(cls) -> str:
        backend = cls.IMAGE_BACKEND
        if backend in {"openrouter", "or"}:
            return "openrouter"
        if backend in {"huggingface", "hf"}:
            return "huggingface"
        if cls.OPENROUTER_API_KEY:
            return "openrouter"
        return "huggingface"

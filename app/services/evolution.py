import base64
import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class EvolutionClient:
    """Client for Evolution API v2 (WhatsApp Web / Business via QR Code)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = settings.evolution_api_url.rstrip("/")
        self.instance = settings.evolution_instance_name

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self.settings.evolution_api_key,
            "Content-Type": "application/json",
        }

    @property
    def _configured(self) -> bool:
        return bool(self.base_url and self.settings.evolution_api_key and self.instance)

    async def send_text(self, to: str, body: str) -> dict[str, Any] | None:
        if not self._configured:
            logger.info("[EVOLUTION SIMULADO -> %s] %s", to, body)
            return None

        clean_number = to.split("@")[0].replace("+", "").strip()
        url = f"{self.base_url}/message/sendText/{self.instance}"
        payload = {
            "number": clean_number,
            "text": body[:4096],
        }
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, headers=self._headers, json=payload)
            if resp.status_code >= 400:
                logger.error("Erro ao enviar via Evolution API (%s): %s", resp.status_code, resp.text)
                resp.raise_for_status()
            return resp.json()

    async def send_image(
        self,
        to: str,
        image_bytes: bytes,
        mime_type: str = "image/jpeg",
        caption: str = "",
    ) -> dict[str, Any] | None:
        if not self._configured:
            logger.info("[EVOLUTION IMAGEM SIMULADA -> %s] (%d bytes, %s) %s", to, len(image_bytes), mime_type, caption)
            return None

        clean_number = to.split("@")[0].replace("+", "").strip()
        clean_mime = (mime_type or "image/jpeg").split(";")[0].strip()
        ext = clean_mime.split("/")[-1] if "/" in clean_mime else "jpg"
        b64_media = base64.b64encode(image_bytes).decode("ascii")
        url = f"{self.base_url}/message/sendMedia/{self.instance}"
        payload = {
            "number": clean_number,
            "mediatype": "image",
            "mimetype": clean_mime,
            "caption": caption[:1024],
            "media": b64_media,
            "fileName": f"cabelo.{ext}",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, headers=self._headers, json=payload)
            if resp.status_code >= 400:
                logger.error("Erro ao enviar imagem via Evolution API (%s): %s", resp.status_code, resp.text)
                resp.raise_for_status()
            return resp.json()

    async def mark_as_read(self, message_id: str) -> None:
        # Optional in Evolution API; no-op keeps interface compatible with WhatsAppClient
        return None

    async def download_media_from_message(self, message_data: dict[str, Any]) -> tuple[bytes, str]:
        """Download incoming audio/image bytes as base64 using Evolution API v2."""
        if not self._configured:
            raise RuntimeError("Evolution API não está configurada.")

        url = f"{self.base_url}/chat/getBase64FromMediaMessage/{self.instance}"
        payload = {
            "message": message_data,
            "convertToMp4": False,
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, headers=self._headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            b64_str = data.get("base64", "")
            mime_type = data.get("mimetype") or data.get("mimeType") or "audio/ogg"
            if "," in b64_str and b64_str.startswith("data:"):
                b64_str = b64_str.split(",", 1)[1]
            # Strip codec parameters like "audio/ogg; codecs=opus" for Gemini compatibility
            mime_type = mime_type.split(";")[0].strip()
            return base64.b64decode(b64_str), mime_type

import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class WhatsAppClient:
    """Client for the official Meta WhatsApp Business Cloud API."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = f"https://graph.facebook.com/{settings.whatsapp_api_version}"

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.settings.whatsapp_access_token}",
            "Content-Type": "application/json",
        }

    async def send_text(self, to: str, body: str) -> dict[str, Any] | None:
        if not self.settings.whatsapp_configured:
            logger.info("[WHATSAPP SIMULADO -> %s] %s", to, body)
            return None

        url = f"{self.base_url}/{self.settings.whatsapp_phone_number_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"preview_url": False, "body": body[:4096]},
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(url, headers=self._headers, json=payload)
            if resp.status_code >= 400:
                logger.error("Erro ao enviar WhatsApp (%s): %s", resp.status_code, resp.text)
                resp.raise_for_status()
            return resp.json()

    async def send_image(
        self,
        to: str,
        image_bytes: bytes,
        mime_type: str = "image/jpeg",
        caption: str = "",
    ) -> dict[str, Any] | None:
        if not self.settings.whatsapp_configured:
            logger.info("[WHATSAPP IMAGEM SIMULADA -> %s] (%d bytes, %s) %s", to, len(image_bytes), mime_type, caption)
            return None

        clean_mime = (mime_type or "image/jpeg").split(";")[0].strip()
        ext = clean_mime.split("/")[-1] if "/" in clean_mime else "jpg"
        upload_url = f"{self.base_url}/{self.settings.whatsapp_phone_number_id}/media"
        auth_headers = {"Authorization": f"Bearer {self.settings.whatsapp_access_token}"}

        async with httpx.AsyncClient(timeout=30.0) as client:
            up_resp = await client.post(
                upload_url,
                headers=auth_headers,
                data={"messaging_product": "whatsapp"},
                files={"file": (f"cabelo.{ext}", image_bytes, clean_mime)},
            )
            if up_resp.status_code >= 400:
                logger.error("Erro ao enviar mídia para Meta (%s): %s", up_resp.status_code, up_resp.text)
                up_resp.raise_for_status()
            media_id = up_resp.json()["id"]

            msg_url = f"{self.base_url}/{self.settings.whatsapp_phone_number_id}/messages"
            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "image",
                "image": {"id": media_id, "caption": caption[:1024]},
            }
            resp = await client.post(msg_url, headers=self._headers, json=payload)
            if resp.status_code >= 400:
                logger.error("Erro ao enviar imagem WhatsApp (%s): %s", resp.status_code, resp.text)
                resp.raise_for_status()
            return resp.json()

    async def mark_as_read(self, message_id: str) -> None:
        if not self.settings.whatsapp_configured:
            return
        url = f"{self.base_url}/{self.settings.whatsapp_phone_number_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": message_id,
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(url, headers=self._headers, json=payload)
        except Exception:
            logger.debug("Não foi possível marcar mensagem %s como lida", message_id)

    async def download_media(self, media_id: str) -> tuple[bytes, str]:
        """Download incoming audio/image bytes from Meta Cloud API."""
        if not self.settings.whatsapp_configured:
            raise RuntimeError("WhatsApp Cloud API não está configurada.")

        meta_url = f"{self.base_url}/{media_id}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            info_resp = await client.get(meta_url, headers={"Authorization": f"Bearer {self.settings.whatsapp_access_token}"})
            info_resp.raise_for_status()
            info = info_resp.json()
            media_url = info["url"]
            mime_type = info.get("mime_type", "audio/ogg")

            file_resp = await client.get(media_url, headers={"Authorization": f"Bearer {self.settings.whatsapp_access_token}"})
            file_resp.raise_for_status()
            return file_resp.content, mime_type

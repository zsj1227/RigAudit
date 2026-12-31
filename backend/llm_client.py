import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple
import httpx

from backend.models import ApiConfig


def _clean_base_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if not url:
        return "https://api.openai.com/v1"
    return url


def _extract_json_block(text: str) -> Optional[Dict[str, Any]]:
    if not text:
        return None
    text = text.strip()
    # Try direct parse
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    # Try fenced code block
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    # Try outermost braces
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except Exception:
            pass
    return None


class BYOKLLMClient:
    """Unified OpenAI-compatible async client using user-supplied API keys."""

    def __init__(self, cfg: Optional[ApiConfig]):
        self.cfg = cfg

    @property
    def enabled(self) -> bool:
        return bool(self.cfg and self.cfg.api_key and self.cfg.api_key.strip())

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.cfg.api_key.strip()}",
            "Content-Type": "application/json",
        }

    async def test_connection(self) -> Tuple[bool, str, int]:
        if not self.enabled:
            return False, "请先填写 API 密钥", 0
        url = f"{_clean_base_url(self.cfg.base_url)}/chat/completions"
        payload = {
            "model": self.cfg.text_model or "gpt-4o-mini",
            "messages": [{"role": "user", "content": "回复OK"}],
            "max_tokens": 8,
            "temperature": 0,
        }
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=18.0) as client:
                resp = await client.post(url, headers=self._headers(), json=payload)
            ms = int((time.perf_counter() - t0) * 1000)
            if resp.status_code == 200:
                return True, f"连接成功 ({self.cfg.text_model})", ms
            detail = resp.text[:200]
            return False, f"接口返回 {resp.status_code}: {detail}", ms
        except Exception as e:
            ms = int((time.perf_counter() - t0) * 1000)
            return False, f"连接失败: {e}", ms

    async def chat_text(
        self,
        system_prompt: str,
        messages: List[Dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 1200,
    ) -> Optional[str]:
        if not self.enabled:
            return None
        url = f"{_clean_base_url(self.cfg.base_url)}/chat/completions"
        full_msgs = [{"role": "system", "content": system_prompt}] + messages
        payload = {
            "model": self.cfg.text_model or "deepseek-chat",
            "messages": full_msgs,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                resp = await client.post(url, headers=self._headers(), json=payload)
            if resp.status_code != 200:
                return None
            data = resp.json()
            return data["choices"][0]["message"]["content"]
        except Exception:
            return None

    async def extract_json(
        self,
        system_prompt: str,
        user_content: str,
        temperature: float = 0.1,
    ) -> Optional[Dict[str, Any]]:
        reply = await self.chat_text(
            system_prompt=system_prompt,
            messages=[{"role": "user", "content": user_content}],
            temperature=temperature,
            max_tokens=1000,
        )
        return _extract_json_block(reply or "")

    async def extract_build_from_image(self, image_base64: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        if not self.enabled:
            return None, "尚未配置 AI 密钥。请先点击右上角「设置 API 密钥」填入支持识图的模型（如通义千问 qwen-vl-max、OpenAI gpt-4o 或 Gemini Flash）。"

        model = (self.cfg.vision_model or "").strip() or (self.cfg.text_model or "").strip()
        if not model:
            return None, "请在 API 设置中填写截图识图模型名称。"

        # Normalize data URI
        if not image_base64.startswith("data:image/"):
            image_base64 = f"data:image/png;base64,{image_base64}"

        url = f"{_clean_base_url(self.cfg.base_url)}/chat/completions"
        prompt = (
            "你是一个专业的台式电脑整机配置单识别专家。请仔细识别图片中的电脑硬件配置单与整机标价，"
            "严格只返回 JSON 对象（不要包含其他解释文字），格式如下：\n"
            "{\n"
            '  "title": "商品或配置单标题",\n'
            '  "quoted_price": 整机标价整数(未识别到填null),\n'
            '  "slots": {\n'
            '    "cpu": "", "motherboard": "", "gpu": "", "ram": "",\n'
            '    "ssd": "", "psu": "", "cooler": "", "case": ""\n'
            "  },\n"
            '  "raw_text": "整理后的多行配置单文本",\n'
            '  "notes": "识别到的额外说明或置信度备注"\n'
            "}"
        )
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": image_base64}},
                    ],
                }
            ],
            "temperature": 0.1,
            "max_tokens": 1000,
        }
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(url, headers=self._headers(), json=payload)
            if resp.status_code != 200:
                return None, f"识图模型调用失败 ({resp.status_code})：当前模型「{model}」可能不支持图片输入，请在设置中更换视觉模型（如 gpt-4o / gemini-2.5-flash / qwen-vl-max）。"
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            parsed = _extract_json_block(content)
            if not parsed:
                return None, "识图返回格式异常，请重试或换更清晰的配置截图。"
            return parsed, None
        except Exception as e:
            return None, f"识图请求异常：{e}"

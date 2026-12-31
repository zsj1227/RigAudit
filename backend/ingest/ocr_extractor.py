from typing import Any, Dict, Optional
from backend.llm_client import BYOKLLMClient
from backend.models import ApiConfig


async def extract_build_from_screenshot(
    image_base64: str,
    filename: str = "screenshot.png",
    api_config: Optional[ApiConfig] = None,
) -> Dict[str, Any]:
    llm = BYOKLLMClient(api_config)
    parsed, err = await llm.extract_build_from_image(image_base64)
    if err or not parsed:
        return {
            "ok": False,
            "error": err or "图片识别失败，请检查模型设置后重试。",
        }

    slots = parsed.get("slots") or {}
    clean_slots = {
        "cpu": str(slots.get("cpu") or "").strip(),
        "motherboard": str(slots.get("motherboard") or "").strip(),
        "gpu": str(slots.get("gpu") or "").strip(),
        "ram": str(slots.get("ram") or "").strip(),
        "ssd": str(slots.get("ssd") or "").strip(),
        "psu": str(slots.get("psu") or "").strip(),
        "cooler": str(slots.get("cooler") or "").strip(),
        "case": str(slots.get("case") or "").strip(),
    }
    filled = sum(1 for v in clean_slots.values() if v)
    quoted_price = parsed.get("quoted_price")
    if isinstance(quoted_price, (int, float)):
        quoted_price = int(quoted_price)
    else:
        quoted_price = None

    raw_text = parsed.get("raw_text") or "\n".join(
        f"{lbl}：{clean_slots[k]}"
        for k, lbl in [
            ("cpu", "CPU"), ("motherboard", "主板"), ("gpu", "显卡"), ("ram", "内存"),
            ("ssd", "固态"), ("psu", "电源"), ("cooler", "散热"), ("case", "机箱"),
        ]
        if clean_slots[k]
    )

    return {
        "ok": True,
        "title": str(parsed.get("title") or f"截图识别配置 ({filename})"),
        "quoted_price": quoted_price,
        "slots": clean_slots,
        "filled_count": filled,
        "raw_text": raw_text,
        "notes": str(parsed.get("notes") or f"已成功识别 {filled}/8 项配置"),
    }

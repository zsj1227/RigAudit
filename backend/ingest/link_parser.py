import re
from typing import Any, Dict, Optional
import httpx
from bs4 import BeautifulSoup

from backend.engine.parser import parse_build_with_optional_llm
from backend.models import ApiConfig


LOGIN_WALL_KEYWORDS = [
    "登录", "扫码登录", "安全验证", "验证码", "滑块", "passport", "login.taobao",
    "login.m.taobao", "passport.jd.com", "verify", "captcha", "人机验证", "访问受限",
]


def detect_platform(text: str) -> str:
    low = (text or "").lower()
    if any(k in low for k in ["jd.com", "3.cn", "京东"]):
        return "京东"
    if any(k in low for k in ["taobao.com", "tmall.com", "tb.cn", "淘宝", "天猫"]):
        return "淘宝/天猫"
    if any(k in low for k in ["douyin.com", "iesdouyin.com", "jinritemai.com", "抖音"]):
        return "抖音电商"
    return "电商链接"


def extract_first_url(text: str) -> Optional[str]:
    m = re.search(r"https?://[^\s\"'<>，。！？【】（）()]+", text or "")
    return m.group(0) if m else None


async def parse_ecommerce_link(url_or_text: str, api_config: Optional[ApiConfig] = None) -> Dict[str, Any]:
    platform = detect_platform(url_or_text)
    url = extract_first_url(url_or_text)
    fetched_title = ""
    fetched_desc = ""
    blocked_by_platform = False
    final_url = url or ""

    # 1. Try polite public HTTP fetch (no anti-bot/CAPTCHA bypass)
    if url:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=10.0) as client:
                resp = await client.get(url, headers=headers)
            final_url = str(resp.url)
            low_final = final_url.lower()
            html = resp.text[:120000] if resp.text else ""
            if any(k in low_final for k in ["login", "passport", "verify", "captcha"]):
                blocked_by_platform = True
            elif html:
                soup = BeautifulSoup(html, "html.parser")
                if soup.title and soup.title.string:
                    fetched_title = soup.title.string.strip()
                og_title = soup.find("meta", property="og:title")
                if og_title and og_title.get("content"):
                    fetched_title = og_title["content"].strip() or fetched_title
                meta_desc = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", property="og:description")
                if meta_desc and meta_desc.get("content"):
                    fetched_desc = meta_desc["content"].strip()

                combined_check = f"{fetched_title} {fetched_desc}".lower()
                if not fetched_title or any(k in combined_check for k in LOGIN_WALL_KEYWORDS):
                    blocked_by_platform = True
        except Exception:
            blocked_by_platform = True

    # 2. Combine share-code text + any publicly fetched title/description
    combined_text = "\n".join(x for x in [url_or_text.strip(), fetched_title, fetched_desc] if x).strip()
    slots, quoted_price = await parse_build_with_optional_llm(combined_text, api_config)
    filled_count = sum(1 for v in slots.model_dump().values() if v)

    # Extract clean product title from share text or page title
    title = fetched_title
    if not title or any(k in title for k in LOGIN_WALL_KEYWORDS):
        m_quote = re.search(r"[「【]([^」】]{4,40})[」】]", url_or_text)
        title = m_quote.group(1).strip() if m_quote else f"{platform}整机商品"

    if filled_count >= 5:
        status = "ok"
        message = f"已从{platform}链接成功提取 {filled_count}/8 项配置信息，可直接进行深度评估。"
    elif filled_count > 0:
        status = "partial"
        if blocked_by_platform:
            message = (
                f"已识别{platform}链接并提取出 {filled_count} 项核心型号（其余详情受平台登录访问限制无法直接拉取）。"
                f"建议将商品详情页配置图直接粘贴到「截图识单」一键补全，或在下方补填剩余配件。"
            )
        else:
            message = (
                f"已提取出 {filled_count} 项配件，商品标题未列出完整 8 大件。"
                f"建议截取详情页配置表粘贴到「截图识单」补全后评估。"
            )
    else:
        status = "blocked" if blocked_by_platform else "empty"
        message = (
            f"{platform}当前页面需要登录或商品链接未包含公开配置文字。"
            f"请直接截取商品详情页配置表，点击右侧按钮转到「截图识单」（支持 Ctrl+V 直接粘贴），1 秒完成完整识别！"
        )

    raw_lines = []
    labels = {
        "cpu": "CPU", "motherboard": "主板", "gpu": "显卡", "ram": "内存",
        "ssd": "固态", "psu": "电源", "cooler": "散热", "case": "机箱",
    }
    for k, lbl in labels.items():
        v = getattr(slots, k)
        if v:
            raw_lines.append(f"{lbl}：{v}")

    return {
        "platform": platform,
        "status": status,
        "blocked": blocked_by_platform,
        "final_url": final_url,
        "title": title,
        "quoted_price": quoted_price,
        "slots": slots.model_dump(),
        "filled_count": filled_count,
        "raw_text": "\n".join(raw_lines) if raw_lines else url_or_text,
        "message": message,
    }

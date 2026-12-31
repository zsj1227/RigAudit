import re
from typing import Optional, Tuple
from backend.models import BuildSlots, ApiConfig
from backend.llm_client import BYOKLLMClient


SLOT_PATTERNS = {
    "cpu": [r"^(?:cpu|处理器|u)\s*[:：\-]?\s*(.+)$"],
    "motherboard": [r"^(?:主板|板子|mb|motherboard)\s*[:：\-]?\s*(.+)$"],
    "gpu": [r"^(?:显卡|独显|gpu)\s*[:：\-]?\s*(.+)$"],
    "ram": [r"^(?:内存|内存条|ram)\s*[:：\-]?\s*(.+)$"],
    "ssd": [r"^(?:固态|固态硬盘|硬盘|ssd|存储)\s*[:：\-]?\s*(.+)$"],
    "psu": [r"^(?:电源|psu)\s*[:：\-]?\s*(.+)$"],
    "cooler": [r"^(?:散热|散热器|水冷|风冷|cooler)\s*[:：\-]?\s*(.+)$"],
    "case": [r"^(?:机箱|箱子|case)\s*[:：\-]?\s*(.+)$"],
}


def parse_build_text_deterministic(raw_text: str) -> Tuple[BuildSlots, Optional[int]]:
    slots = BuildSlots()
    quoted_price: Optional[int] = None
    if not raw_text:
        return slots, quoted_price

    # Extract explicit total price if present
    m_price = re.search(r"(?:总价|整机价|标价|价格|到手|售价|预算)\s*[:：¥￥]?\s*(\d{4,6})", raw_text)
    if not m_price:
        m_price = re.search(r"[¥￥]\s*(\d{4,6})", raw_text)
    if m_price:
        quoted_price = int(m_price.group(1))

    # Split by newline, and also split inline '+' separated build lists (e.g. "7800X3D + B650M迫击炮 + 5070Ti")
    raw_lines = [ln.strip() for ln in re.split(r"[\r\n]+", raw_text) if ln.strip()]
    lines = []
    for ln in raw_lines:
        # Remove URLs before tokenizing parts so URLs don't pollute component names
        cleaned = re.sub(r"https?://\S+", " ", ln).strip()
        if not cleaned:
            continue
        if re.search(r"\s[+＋]\s|＋", cleaned):
            segs = [s.strip() for s in re.split(r"\s+[+＋]\s+|＋", cleaned) if s.strip()]
            lines.extend(segs)
        else:
            lines.append(cleaned)

    unmatched_lines = []
    for ln in lines:
        matched = False
        for field, patterns in SLOT_PATTERNS.items():
            for pat in patterns:
                m = re.match(pat, ln, flags=re.I)
                if m:
                    val = m.group(1).strip()
                    if not getattr(slots, field):
                        setattr(slots, field, val)
                    matched = True
                    break
            if matched:
                break
        if not matched:
            unmatched_lines.append(ln)

    # Heuristic assignment for unlabeled lines (e.g. "7800X3D + B650M迫击炮 + 5070Ti")
    for ln in unmatched_lines:
        low = ln.lower()
        if not slots.cpu and any(k in low for k in ["i3", "i5", "i7", "i9", "ultra", "ryzen", "r5", "r7", "r9", "7500f", "7800x3d", "9800x3d", "9600x", "9700x", "9950x", "12400", "12600", "13400", "13600", "14400", "14600", "14700", "14900", "5600"]):
            slots.cpu = ln
        elif not slots.motherboard and any(k in low for k in ["h610", "b660", "b760", "z690", "z790", "b860", "z890", "a520", "b550", "a620", "b650", "b850", "x670", "x870", "迫击炮", "重炮手", "小雕", "终结者", "挑战者", "主板"]):
            slots.motherboard = ln
        elif not slots.gpu and any(k in low for k in ["rtx", "rx", "4060", "4070", "4080", "4090", "5060", "5070", "5080", "5090", "7800xt", "9070", "显卡", "战斧", "金属大师", "万图师"]):
            slots.gpu = ln
        elif not slots.psu and (re.search(r"(?<!\d)\d{3,4}\s*w(?![a-z0-9])", low) or any(k in low for k in ["电源", "海韵", "振华", "atx3", "金牌", "铜牌", "全模组", "黑钻", "xp850", "xp750"])):
            slots.psu = ln
        elif not slots.ssd and any(k in low for k in ["ssd", "nvme", "固态", "致态", "7100", "990", "sn850", "sn770", "sd10", "铠侠", "qlc", "tlc", "2tb", "1tb", "4tb"]):
            slots.ssd = ln
        elif not slots.ram and any(k in low for k in ["ddr4", "ddr5", "d4", "d5", "内存", "6000", "3200", "3600", "掠夺者", "金百达", "光威", "海力士"]):
            slots.ram = ln
        elif not slots.cooler and any(k in low for k in ["水冷", "风冷", "热管", "散热", "pa120", "ax120", "ps120", "gl360", "360", "240", "双塔", "单塔"]):
            slots.cooler = ln
        elif not slots.case and any(k in low for k in ["机箱", "海景房", "鬼斧", "朱雀", "flux", "闷罐", "ap201", "趣造", "mesh"]):
            slots.case = ln

    return slots, quoted_price


async def parse_build_with_optional_llm(
    raw_text: str,
    api_config: Optional[ApiConfig] = None,
) -> Tuple[BuildSlots, Optional[int]]:
    slots, quoted_price = parse_build_text_deterministic(raw_text)
    filled = sum(1 for v in slots.model_dump().values() if v)
    # If deterministic parser got fewer than 5 parts and user has an API key, ask LLM to extract cleanly
    llm = BYOKLLMClient(api_config)
    if filled < 5 and llm.enabled and raw_text.strip():
        sys_prompt = (
            "从用户提供的杂乱台式机配置文案/电商商品描述中提取 8 大配件与整机标价，严格输出 JSON：\n"
            '{"quoted_price": 整数或null, "slots": {"cpu":"", "motherboard":"", "gpu":"", "ram":"", "ssd":"", "psu":"", "cooler":"", "case":""}}'
        )
        res = await llm.extract_json(sys_prompt, raw_text)
        if res and isinstance(res.get("slots"), dict):
            s_dict = slots.model_dump()
            for k, v in res["slots"].items():
                if k in s_dict and v and not s_dict[k]:
                    s_dict[k] = str(v).strip()
            slots = BuildSlots(**s_dict)
            if not quoted_price and isinstance(res.get("quoted_price"), (int, float)):
                quoted_price = int(res["quoted_price"])
    return slots, quoted_price

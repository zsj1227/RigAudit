import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

KB_PATH = Path(__file__).resolve().parent.parent / "data" / "hardware_kb.json"


def _norm(s: str) -> str:
    return re.sub(r"[\s\-_（）()【】\[\]:：/]+", "", (s or "").lower())


class HardwareKB:
    def __init__(self) -> None:
        with open(KB_PATH, "r", encoding="utf-8") as f:
            self.data: Dict[str, Any] = json.load(f)

    @property
    def assembly_fee_baseline(self) -> int:
        return int(self.data.get("meta", {}).get("assembly_fee_baseline_cny", 250))

    def _match_category(self, category: str, query: str) -> Optional[Dict[str, Any]]:
        if not query or not query.strip():
            return None
        q_raw = query.lower().strip()
        q_norm = _norm(query)
        best: Optional[Tuple[int, Dict[str, Any]]] = None

        for item in self.data.get(category, []):
            score = 0
            name_norm = _norm(item["name"])
            if q_norm and (q_norm in name_norm or name_norm in q_norm):
                score = max(score, min(len(q_norm), len(name_norm)) * 3)
            for alias in item.get("aliases", []):
                a_norm = _norm(alias)
                if not a_norm:
                    continue
                if a_norm in q_norm or alias.lower() in q_raw:
                    # Longer alias matches are far more specific (e.g. 4070tis vs 4070)
                    score = max(score, len(a_norm) * 5)
            if score > 0 and (best is None or score > best[0]):
                best = (score, item)

        return dict(best[1]) if best else None

    def match_cpu(self, text: str) -> Dict[str, Any]:
        hit = self._match_category("cpus", text)
        if hit:
            hit["matched"] = True
            hit["input_name"] = text
            return hit
        return {
            "id": "cpu_unknown", "name": text or "未填写 CPU", "input_name": text,
            "matched": False, "brand": "Unknown", "socket": "UNKNOWN",
            "ddr_support": ["DDR4", "DDR5"], "pl2_w": 120, "gaming_w": 65,
            "gaming_score": 70, "prod_score": 70, "price_cny": 1200,
            "tier": "B", "tier_label": "常规型号", "specs": ["待人工复核具体型号"],
            "comment": "该型号暂未收录详细功耗基准，已按主流中端处理器估算。"
        }

    def match_motherboard(self, text: str) -> Dict[str, Any]:
        low = (text or "").lower()
        # Check explicit "丐板 / 无马甲" cues with H610/B760/A620
        hit = self._match_category("motherboards", text)
        if hit:
            hit["matched"] = True
            hit["input_name"] = text
            # Detect explicit DDR4/DDR5 override in input string
            if "d4" in low or "ddr4" in low:
                hit["ddr"] = "DDR4"
            elif "d5" in low or "ddr5" in low:
                hit["ddr"] = "DDR5"
            return hit

        ddr = "DDR4" if ("d4" in low or "ddr4" in low) else "DDR5"
        socket = "AM5" if any(k in low for k in ["b650", "b850", "x670", "x870", "a620"]) else (
            "LGA1700" if any(k in low for k in ["h610", "b660", "b760", "z690", "z790"]) else (
                "LGA1851" if any(k in low for k in ["b860", "z890"]) else (
                    "AM4" if any(k in low for k in ["b450", "b550", "a520"]) else "UNKNOWN"
                )
            )
        )
        is_gaiban = any(k in low for k in ["丐", "无马甲", "h610", "a520", "a620"])
        return {
            "id": "mb_unknown", "name": text or "未填写主板", "input_name": text,
            "matched": False, "socket": socket, "chipset": "未知", "ddr": ddr,
            "form_factor": "M-ATX", "vrm_spec": "未收录具体相数",
            "vrm_max_w": 110 if is_gaiban else 180,
            "has_vrm_heatsink": not is_gaiban, "pcb_layers": 4 if is_gaiban else 6,
            "m2_slots": 1 if is_gaiban else 2,
            "price_cny": 450 if is_gaiban else 899,
            "tier": "C" if is_gaiban else "B",
            "tier_label": "疑似入门丐板" if is_gaiban else "常规主板",
            "specs": [ddr, "建议核实供电相数与散热装甲"],
            "comment": "未精准匹配到具体子型号，建议下单前向商家确认具体后缀型号与供电散热马甲。",
            "advice": "向商家问清完整型号（如是否带马甲、几相 DrMOS、几个 M.2）。"
        }

    def match_gpu(self, text: str) -> Dict[str, Any]:
        low = (text or "").lower()
        if any(k in low for k in ["核显", "无独显", "集显"]) and not any(k in low for k in ["rtx", "rx", "40", "50", "7800", "9070"]):
            return {
                "id": "gpu_igpu", "name": text or "处理器核显", "input_name": text,
                "matched": True, "vram_gb": 0, "tdp_w": 0, "length_mm": 0, "needs_atx3": False,
                "gaming_score": 20, "ai_score": 15, "price_cny": 0,
                "tier": "B", "tier_label": "核显方案", "specs": ["无独立显卡", "低功耗办公"],
                "comment": "核显方案适合办公影音，不适合中大型 3A 游戏与本地大模型。"
            }

        hit = self._match_category("gpus", text)
        if hit:
            hit["matched"] = True
            hit["input_name"] = text
            # Detect VRAM overrides (e.g. 4060 Ti 16G vs 8G)
            m_vram = re.search(r"(\d{1,2})\s*g(?:b)?\b", low)
            if m_vram:
                v = int(m_vram.group(1))
                if v in (8, 12, 16, 24, 32):
                    hit["vram_gb"] = v
            # Detect cooler tier ("丐版/双风扇短卡" vs "三风扇/魔龙/猛禽/金属大师/TUF")
            if any(k in low for k in ["双风扇", "单风扇", "短卡", "缩水"]) and hit["tdp_w"] >= 240:
                hit["tier"] = "C"
                hit["tier_label"] = "散热缩水丐卡"
                hit["specs"] = [f"{hit['vram_gb']}GB显存", f"{hit['tdp_w']}W TDP", "双风扇薄散热偏热"]
                hit["comment"] = f"核心性能不缩水，但 {hit['tdp_w']}W 功耗配双风扇薄散热在高负载下温度和噪音偏高，建议加 150~300 元选大厂三风扇版本。"
            elif any(k in low for k in ["战斧", "万图师", "电竞叛客", "映众", "丐版"]) and "双风扇" not in low:
                hit["tier"] = "B" if hit["tier"] in ("S", "A") else hit["tier"]
                hit["tier_label"] = "大厂可买丐"
                hit["specs"] = [f"{hit['vram_gb']}GB显存", f"{hit['tdp_w']}W TDP", "三风扇性价比版"]
                hit["comment"] = "虽是大厂入门系列，但核心不缩水且配三风扇散热，属于性价比很高的“可买丐”。"
            return hit

        return {
            "id": "gpu_unknown", "name": text or "未填写显卡", "input_name": text,
            "matched": False, "vram_gb": 12, "tdp_w": 220, "length_mm": 300, "needs_atx3": True,
            "gaming_score": 72, "ai_score": 68, "price_cny": 3500,
            "tier": "B", "tier_label": "常规独显", "specs": ["建议确认具体核心与散热风扇数"],
            "comment": "未精准匹配到显卡型号，建议核实显存容量、散热规模及是否全新行货。"
        }

    def match_psu(self, text: str) -> Dict[str, Any]:
        low = (text or "").lower()
        # Extract wattage first
        m_w = re.search(r"(\d{3,4})\s*w", low)
        parsed_w = int(m_w.group(1)) if m_w else None

        # Explicit danger cues override brand matching
        if any(k in low for k in ["杂牌", "山寨", "双管正激", "虚标", "非atx3", "网吧电源", "白牌电源"]):
            hit = dict(self.data["psus"][-1])
            hit["matched"] = True
            hit["input_name"] = text
            if parsed_w:
                hit["wattage"] = parsed_w
            return hit

        hit = self._match_category("psus", text)
        if hit:
            hit["matched"] = True
            hit["input_name"] = text
            if parsed_w:
                hit["wattage"] = parsed_w
            if "atx3" in low or "atx 3" in low or "pcie5" in low:
                hit["atx3"] = True
            return hit

        w = parsed_w or 650
        has_gold = "金牌" in low or "白金" in low or "gold" in low or "platinum" in low
        has_atx3 = "atx3" in low or "atx 3" in low or "12v-2x6" in low
        has_brand = any(b in low for b in ["海韵", "振华", "华硕", "微星", "酷冷", "先马", "利民", "长城", "九州风神", "航嘉", "全汉", "鑫谷", "安钛克"])
        if not has_brand:
            return {
                "id": "psu_unbranded", "name": text or "未标明品牌电源", "input_name": text,
                "matched": False, "wattage": w, "atx3": has_atx3,
                "spl_tier": "未标明型号（高风险）", "pplp_grade": "待核查",
                "topology": "未知（商家未标明具体型号极易偷换低端方案）",
                "capacitor": "未知", "warranty_years": 3, "price_cny": 299,
                "tier": "F", "tier_label": "型号不明高危",
                "specs": [f"{w}W", "未写明具体型号", "警惕偷工减料"],
                "comment": "配置单未写明具体电源品牌与系列型号，是电商整机缩水重灾区，下单前必须让商家书面确认具体型号。"
            }
        return {
            "id": "psu_generic_brand", "name": text, "input_name": text,
            "matched": False, "wattage": w, "atx3": has_atx3,
            "spl_tier": "Tier B (估算)" if has_gold else "Tier C (估算)",
            "pplp_grade": "主流合格", "topology": "主动PFC + LLC + DC-DC" if has_gold else "主流入门架构",
            "capacitor": "主流电容", "warranty_years": 7 if has_gold else 3,
            "price_cny": 529 if w >= 800 else (429 if w >= 700 else 319),
            "tier": "A" if (has_gold and has_atx3) else "B",
            "tier_label": "主流品牌款" if has_gold else "入门品牌款",
            "specs": [f"{w}W", "金牌" if has_gold else "铜牌/常规", "ATX 3.x" if has_atx3 else "需核实ATX3.x"],
            "comment": "知名品牌电源，建议下单前确认具体系列是否原生支持 ATX 3.0/3.1。"
        }

    def match_ssd(self, text: str) -> Dict[str, Any]:
        low = (text or "").lower()
        cap_tb = 2.0
        m_tb = re.search(r"(\d+)\s*t(?:b)?\b", low)
        m_gb = re.search(r"(500|512|256)\s*g", low)
        if m_tb:
            cap_tb = float(m_tb.group(1))
        elif m_gb:
            cap_tb = 0.5

        if any(k in low for k in ["白牌", "杂牌", "qlc", "黑片", "白片"]):
            hit = dict(self.data["ssds"][-1])
            hit["matched"] = True
            hit["input_name"] = text
            hit["capacity_tb"] = cap_tb
            hit["price_cny"] = int(hit["price_cny"] * (cap_tb / 2.0))
            return hit

        hit = self._match_category("ssds", text)
        if hit:
            hit["matched"] = True
            hit["input_name"] = text
            hit["capacity_tb"] = cap_tb
            hit["price_cny"] = max(220, int(hit["price_cny"] * (cap_tb / 2.0)))
            return hit

        return {
            "id": "ssd_unknown", "name": text or "未填写固态硬盘", "input_name": text,
            "matched": False, "capacity_tb": cap_tb, "nand": "待核实 (确认是否原厂TLC)",
            "has_dram": False, "swap_risk": "中等",
            "price_cny": int(680 * (cap_tb / 2.0)),
            "tier": "B", "tier_label": "常规固态",
            "specs": [f"{cap_tb:g}TB NVMe", "建议确认主控与TLC颗粒"],
            "comment": "未写明具体颗粒与型号，购买前请确认不是无缓 QLC 或白牌拆机盘。"
        }

    def match_ram(self, text: str) -> Dict[str, Any]:
        low = (text or "").lower()
        ddr = "DDR4" if ("d4" in low or "ddr4" in low or "3200" in low or "3600" in low) else "DDR5"
        gb = 32
        if "64" in low or "32g×2" in low or "32gx2" in low or "32*2" in low:
            gb = 64
        elif "16g" in low and not any(k in low for k in ["16g×2", "16gx2", "16*2", "32g"]):
            gb = 16

        if "杂牌" in low or ("ddr4" in low and "3200" in low and not any(b in low for b in ["金士顿", "威刚", "芝奇", "海盗船", "英睿达", "金百达", "光威"])):
            hit = dict(self.data["rams"][-1])
            hit["matched"] = True
            hit["input_name"] = text
            hit["ddr"] = ddr
            hit["gb"] = gb
            return hit

        hit = self._match_category("rams", text)
        if hit:
            hit["matched"] = True
            hit["input_name"] = text
            hit["ddr"] = ddr
            hit["gb"] = gb
            if gb == 64 and hit["price_cny"] < 1000:
                hit["price_cny"] = 1499 if ddr == "DDR5" else 699
            elif gb == 16:
                hit["price_cny"] = int(hit["price_cny"] * 0.55)
            return hit

        return {
            "id": "ram_generic", "name": text or "未填写内存", "input_name": text,
            "matched": False, "ddr": ddr, "gb": gb,
            "price_cny": (680 if gb == 32 else (1450 if gb == 64 else 380)) if ddr == "DDR5" else (360 if gb == 32 else 199),
            "tier": "A" if ddr == "DDR5" else "B",
            "tier_label": "主流内存",
            "specs": [f"{gb}GB {ddr}"],
            "comment": "建议优先选择双通道（两根套装），DDR5 优选 6000MHz CL30。"
        }

    def match_cooler(self, text: str) -> Dict[str, Any]:
        low = (text or "").lower()
        if "360" in low or "水冷" in low:
            hit = dict(self.data["coolers"][0])
            hit["matched"] = True
            hit["input_name"] = text
            if "240" in low:
                hit["max_w"] = 230
                hit["is_aio360"] = False
                hit["price_cny"] = 259
            return hit
        hit = self._match_category("coolers", text)
        if hit:
            hit["matched"] = True
            hit["input_name"] = text
            return hit
        return {
            "id": "cooler_generic", "name": text or "常规风冷散热器", "input_name": text,
            "matched": False, "max_w": 160, "height_mm": 152, "is_aio360": False,
            "price_cny": 119, "tier": "B", "tier_label": "常规风冷",
            "specs": ["常规解热 ~160W"], "comment": "中低功耗处理器够用，高功耗 i7/i9 建议升级 360 水冷。"
        }

    def match_case(self, text: str) -> Dict[str, Any]:
        hit = self._match_category("cases", text)
        if hit:
            hit["matched"] = True
            hit["input_name"] = text
            return hit
        return {
            "id": "case_generic", "name": text or "主流中塔机箱", "input_name": text,
            "matched": False, "max_gpu_mm": 350, "max_cooler_mm": 165, "supports_aio360": True,
            "airflow": "B", "price_cny": 199, "tier": "B", "tier_label": "常规机箱",
            "specs": ["常规中塔尺寸", "注意确认显卡限长与进风风道"],
            "comment": "建议优先选择前面板带透气网孔的机箱，避免玻璃全封闭闷罐。"
        }

    def get_reference_tables(self) -> Dict[str, Any]:
        return {
            "mobo": [
                {
                    "name": m["name"],
                    "chipset": f"{m['chipset']} ({m['socket']})",
                    "vrm": m["vrm_spec"],
                    "cooling_pcb": f"{'带完整装甲' if m['has_vrm_heatsink'] else '无/简陋马甲'} / {m['pcb_layers']}层PCB",
                    "max_cpu_w": f"持续 ~{m['vrm_max_w']}W",
                    "tier": m["tier"],
                    "tier_label": m["tier_label"],
                }
                for m in self.data["motherboards"]
            ],
            "psu": [
                {
                    "name": p["name"],
                    "spec": f"{p['wattage']}W / {'ATX 3.x' if p['atx3'] else '非ATX 3.x'}",
                    "topology": p["topology"],
                    "rating": f"{p['spl_tier']} / {p['pplp_grade']}",
                    "capacitor": f"{p['capacitor']} / {p['warranty_years']}年保",
                    "tier": p["tier"],
                    "tier_label": p["tier_label"],
                }
                for p in self.data["psus"]
            ],
            "ssd": [
                {
                    "name": s["name"],
                    "nand": s["nand"],
                    "dram": "独立 DRAM 缓存" if s["has_dram"] else "无缓 / HMB",
                    "risk": s["swap_risk"],
                    "price": f"¥{s['price_cny']} (2TB参考)",
                    "tier": s["tier"],
                    "tier_label": s["tier_label"],
                }
                for s in self.data["ssds"]
            ],
        }

import math
import uuid
from typing import Any, Dict, List, Optional

from backend.engine.kb_loader import HardwareKB
from backend.engine.parser import parse_build_with_optional_llm
from backend.llm_client import BYOKLLMClient
from backend.models import AuditRequest

SCENARIO_LABELS = {
    "gaming2k": "2K 高刷 3A / 网游",
    "gaming4k": "4K 光追 3A 游戏",
    "ai": "本地 AI 大模型 / 深度学习",
    "creator": "剪辑 / 3D 渲染生产力",
    "office": "日常办公 / 静音家用",
}

# Strict tier scoring: B-tier is merely passing, C-tier is clearly cut-down, F-tier is hard fail
TIER_POINTS = {"S": 96, "A": 86, "B": 68, "C": 44, "F": 12}


def _resolve_scenario_label(scenario: str, custom_scenario: str) -> str:
    if scenario == "custom":
        return custom_scenario.strip() or "自定义使用场景"
    return SCENARIO_LABELS.get(scenario, scenario or "通用装机场景")


def _scenario_profile(scenario: str, custom_scenario: str) -> str:
    if scenario != "custom":
        return scenario
    low = (custom_scenario or "").lower()
    if any(k in low for k in ["ai", "大模型", "深度学习", "llm", "32b", "70b", "comfyui", "stable diffusion", "炼丹"]):
        return "ai"
    if any(k in low for k in ["4k", "光追"]):
        return "gaming4k"
    if any(k in low for k in ["剪辑", "pr", "ae", "达芬奇", "blender", "渲染", "建模", "cad", "生产力"]):
        return "creator"
    if any(k in low for k in ["办公", "静音", "股票", "看盘", "学习", "追剧"]):
        return "office"
    return "gaming2k"


def _expected_gpu_tier_for_budget(budget: int, profile: str) -> Optional[Dict[str, Any]]:
    if profile == "office":
        return None
    if budget >= 18000:
        return {"min_score": 95, "min_vram": 16, "example": "RTX 5080 / 4090 / 5090D 级别"}
    if budget >= 11500:
        return {"min_score": 89, "min_vram": 16, "example": "RTX 5070 Ti / RX 9070 XT (16G) 级别"}
    if budget >= 8200:
        return {"min_score": 82, "min_vram": 12, "example": "RTX 5070 / 4070 SUPER / RX 9070 级别"}
    if budget >= 6000:
        return {"min_score": 74, "min_vram": 12, "example": "RTX 5060 Ti 16G / RX 7800 XT 级别"}
    if budget >= 4500:
        return {"min_score": 60, "min_vram": 8, "example": "RTX 4060 / 5060 级别"}
    return None


async def run_full_audit(req: AuditRequest, kb: HardwareKB) -> Dict[str, Any]:
    # 1. Resolve 8 slots + quoted price
    slots = req.slots
    extracted_price: Optional[int] = None
    if slots is None or not any(slots.model_dump().values()):
        slots, extracted_price = await parse_build_with_optional_llm(req.raw_text, req.api_config)

    slots_dict = slots.model_dump()
    cpu = kb.match_cpu(slots_dict["cpu"])
    mobo = kb.match_motherboard(slots_dict["motherboard"])
    gpu = kb.match_gpu(slots_dict["gpu"])
    ram = kb.match_ram(slots_dict["ram"])
    ssd = kb.match_ssd(slots_dict["ssd"])
    psu = kb.match_psu(slots_dict["psu"])
    cooler = kb.match_cooler(slots_dict["cooler"])
    case = kb.match_case(slots_dict["case"])

    matched_list = [
        ("CPU", cpu),
        ("主板", mobo),
        ("显卡", gpu),
        ("内存", ram),
        ("固态硬盘", ssd),
        ("电源", psu),
        ("散热器", cooler),
        ("机箱", case),
    ]

    # 2. Power calculation
    base_sys_w = 55
    load_watts = int(cpu["pl2_w"] * 0.85 + gpu["tdp_w"] + base_sys_w)
    peak_watts = int(cpu["pl2_w"] + gpu["tdp_w"] * 1.45 + base_sys_w)
    psu_watts = int(psu["wattage"])
    recommended_psu_w = max(550, int(math.ceil(load_watts * 1.45 / 50.0) * 50))
    load_ratio = min(100, round(load_watts / max(psu_watts, 1) * 100))

    # 3. Strict Compatibility & Gaiban Checks
    alerts: List[Dict[str, Any]] = []
    compat_checks: List[Dict[str, Any]] = []
    optimizations: List[Dict[str, Any]] = []
    strict_penalties = 0  # Accumulates strict deductions for non-fatal flaws

    # 3.0 Zero-tolerance check for vague / unmatched key parts
    unmatched_critical = [cat for cat, p in matched_list if not p.get("matched", True) and cat in ("主板", "电源", "固态硬盘", "显卡")]
    if unmatched_critical:
        strict_penalties += len(unmatched_critical) * 4
        alerts.append({
            "level": "warn",
            "tag": "严苛审查 · 型号标注模糊",
            "title": f"{'、'.join(unmatched_critical)} 未写明精确子型号，存在偷换缩水风险",
            "desc": "任何不写明完整品牌与具体系列型号的配置单都不应直接下单（例如只写“一线主板/品牌电源/高速固态”），务必让商家白纸黑字写进订单备注。",
            "source": "严苛透明度审查"
        })

    # 3a. Socket compatibility
    if cpu["socket"] != "UNKNOWN" and mobo["socket"] != "UNKNOWN":
        if cpu["socket"] != mobo["socket"]:
            compat_checks.append({"name": f"CPU 与主板接口 ({cpu['socket']} / {mobo['socket']})", "status": "danger", "text": "硬不兼容！无法安装"})
            alerts.append({
                "level": "danger",
                "tag": "致命 · 平台硬不兼容",
                "title": f"{cpu['name']} ({cpu['socket']}) 与 {mobo['name']} ({mobo['socket']}) 接口不匹配",
                "desc": "两者针脚/插座物理不兼容，根本无法装机点亮，必须更换匹配芯片组的主板或处理器。",
                "source": "平台接口规范校验"
            })
        else:
            compat_checks.append({"name": f"CPU 与主板接口 ({cpu['socket']})", "status": "ok", "text": "物理匹配"})
    else:
        strict_penalties += 3
        compat_checks.append({"name": "CPU 与主板接口", "status": "warn", "text": "型号不明确，需核实插槽"})

    # 3b. Motherboard VRM vs CPU PL2 (strict headroom threshold)
    vrm_max = int(mobo.get("vrm_max_w", 160))
    cpu_pl2 = int(cpu.get("pl2_w", 120))
    vrm_score = TIER_POINTS.get(mobo["tier"], 65)
    if vrm_max < cpu_pl2 * 0.78:
        vrm_score = min(vrm_score, 15)
        compat_checks.append({"name": "主板供电 (VRM) 带载能力", "status": "danger", "text": f"严重不足 ({vrm_max}W < {cpu_pl2}W)"})
        alerts.append({
            "level": "danger",
            "tag": "致命 · 主板供电严重缩水",
            "title": f"{mobo['name']} 带 {cpu['name']}（满载 {cpu_pl2}W）必撞温度墙降频",
            "desc": f"该主板供电仅「{mobo['vrm_spec']}」，持续带载上限约 {vrm_max}W，且{'具备' if mobo.get('has_vrm_heatsink') else '缺乏完整'}散热马甲。典型小马拉大车，CPU 满载性能会被强行锁死降频。",
            "source": "主板供电严苛校验"
        })
        rec_mb = "微星 MAG B760M 迫击炮 II DDR5 (¥1199)" if cpu["socket"] == "LGA1700" else "微星 MAG B650M 迫击炮 WIFI (¥1149)"
        optimizations.append({
            "part": "主板（解决供电过热降频）",
            "old": f"{mobo['input_name'] or mobo['name']} (¥{mobo['price_cny']})",
            "next": rec_mb,
            "delta": f"+¥{max(0, 1149 - mobo['price_cny'])}",
            "reason": "升级至 12 相以上 DrMOS + 全覆盖散热装甲，避免高负载撞供电墙。"
        })
    elif vrm_max < cpu_pl2 * 1.15:
        vrm_score = min(vrm_score, 52)
        strict_penalties += 4
        compat_checks.append({"name": "主板供电 (VRM) 带载能力", "status": "warn", "text": f"余量偏紧 ({vrm_max}W / {cpu_pl2}W)"})
        alerts.append({
            "level": "warn",
            "tag": "严苛提醒 · 主板供电余量不足",
            "title": f"{mobo['name']} 带 {cpu['name']} 缺乏安全冗余（{vrm_max}W vs 满载 {cpu_pl2}W）",
            "desc": "虽然日常轻载能开机，但夏季高温或长时间满载渲染时 VRM 温度偏高且不利于后续升级。",
            "source": "主板供电严苛校验"
        })
    else:
        compat_checks.append({"name": "主板供电 (VRM) 带载能力", "status": "ok", "text": f"余量充足 ({vrm_max}W ≥ {cpu_pl2}W)"})

    if mobo["tier"] == "B" and (req.quoted_price or 0) >= 8500:
        vrm_score = min(vrm_score, 66)
        strict_penalties += 3
        alerts.append({
            "level": "warn",
            "tag": "严苛挑刺 · 高价机配二线/入门板",
            "title": "总价已达中高端区间，主板仍停留在二线够用级，BIOS 调校与扩展一般",
            "desc": f"当前主板为 {mobo['name']}，属于省钱妥协款。在 ¥8,500+ 预算下建议直接上一线重炮手/迫击炮级主板，售后与内存兼容性更省心。",
            "source": "价位匹配度审查"
        })

    # 3c. RAM DDR compatibility + strict capacity / platform check
    if mobo["ddr"] != ram["ddr"]:
        compat_checks.append({"name": f"内存与主板代际 ({ram['ddr']} / {mobo['ddr']})", "status": "danger", "text": "代际不兼容！无法插入"})
        alerts.append({
            "level": "danger",
            "tag": "致命 · 内存代际不兼容",
            "title": f"主板仅支持 {mobo['ddr']}，无法插入 {ram['ddr']} 内存",
            "desc": "DDR4 与 DDR5 防呆口位置不同，不能混用，必须统一为同一代内存与主板。",
            "source": "内存代际校验"
        })
    elif cpu["ddr_support"] and ram["ddr"] not in cpu["ddr_support"]:
        compat_checks.append({"name": f"内存与平台代际 ({ram['ddr']})", "status": "danger", "text": f"{cpu['socket']} 不支持 {ram['ddr']}"})
    else:
        compat_checks.append({"name": f"内存与主板代际 ({ram['ddr']} {ram['gb']}GB)", "status": "ok", "text": "兼容匹配"})

    if ram["gb"] <= 16 and (req.quoted_price or 0) >= 5000:
        strict_penalties += 4
        alerts.append({
            "level": "warn",
            "tag": "严苛挑刺 · 内存容量偏小",
            "title": "5000 元以上新装机仍只给 16GB 内存，多开游戏与后台极易爆内存",
            "desc": "当前大型游戏 + 浏览器 + 语音/录屏轻松突破 16GB 占用，强烈建议直接上 32GB (16G×2) 双通道。",
            "source": "内存规格审查"
        })

    if ram["ddr"] == "DDR4" and (req.quoted_price or 0) >= 6500:
        strict_penalties += 5
        alerts.append({
            "level": "warn",
            "tag": "严苛挑刺 · 高价买老平台 DDR4",
            "title": "预算超过 ¥6,500 仍停留在 DDR4 平台，网游 1% Low 帧吃亏且无升级空间",
            "desc": "中高端价位新装机强烈建议直接切入 DDR5 6000 C30 平台，不要花大价钱帮商家清 DDR4 库存。",
            "source": "平台代际审查"
        })

    # 3d. PSU Safety & ATX 3.x & Headroom (strict)
    psu_score = TIER_POINTS.get(psu["tier"], 65)
    if psu["tier"] == "F":
        psu_score = 12
        compat_checks.append({"name": "电源安全等级与接口", "status": "danger", "text": f"{psu['tier_label']} · 高危避坑"})
        alerts.append({
            "level": "danger",
            "tag": "致命 · 电源高危雷品",
            "title": f"{psu['input_name'] or psu['name']} 存在严重安全与断电隐患",
            "desc": f"当前电源属于「{psu['spl_tier']}」，架构为「{psu['topology']}」。电源是整机安全红线，绝不允许任何妥协。",
            "source": "电源安全严苛评级"
        })
        rec_psu = "先马 XP850 V3 ATX3.1 金牌全模组 (¥569)" if recommended_psu_w <= 850 else "振华 LEADEX VII PRO 1000W ATX3.1 (¥1099)"
        optimizations.append({
            "part": "电源（消除整机安全炸弹）",
            "old": f"{psu['input_name'] or psu['name']} (¥{psu['price_cny']})",
            "next": rec_psu,
            "delta": f"+¥{max(0, (569 if recommended_psu_w <= 850 else 1099) - psu['price_cny'])}",
            "reason": "升级主动 PFC + LLC + DC-DC 金牌全模组与原生 12V-2x6 接口，守住整机安全底线。"
        })
    elif peak_watts > psu_watts or (gpu.get("needs_atx3") and not psu.get("atx3") and gpu["tdp_w"] >= 200):
        psu_score = min(psu_score, 42)
        strict_penalties += 6
        reason_txt = f"峰值 {peak_watts}W 超过电源 {psu_watts}W" if peak_watts > psu_watts else "缺少原生 ATX 3.x (12V-2x6) 接口"
        compat_checks.append({"name": "电源功率与 ATX 3.x 规范", "status": "warn", "text": reason_txt})
        alerts.append({
            "level": "warn",
            "tag": "严苛警告 · 电源规范或余量不足",
            "title": f"{psu_watts}W 电源面对当前配置（峰值 {peak_watts}W）不符合高安全冗余标准",
            "desc": f"强烈建议更换 ≥{recommended_psu_w}W 的原生 ATX 3.0/3.1 金牌全模组电源，避免转接线隐患与瞬时掉电。",
            "source": "瞬时功耗峰值校验"
        })
    elif not psu.get("atx3") and (req.quoted_price or 0) >= 6000:
        psu_score = min(psu_score, 62)
        strict_penalties += 3
        compat_checks.append({"name": "电源功率与 ATX 3.x 规范", "status": "warn", "text": "非 ATX 3.x 电源，未来升级受限"})
        alerts.append({
            "level": "warn",
            "tag": "严苛挑刺 · 电源仍为旧版非 ATX 3.x",
            "title": "6000 元以上主机仍配旧规范铜牌/非 ATX 3.x 电源，缺乏升级余量",
            "desc": "加 150~200 元即可换国产高分 ATX 3.1 金牌全模组（如先马 XP750 V3），电涌保护与线材体验提升明显。",
            "source": "电源规范审查"
        })
    else:
        compat_checks.append({"name": "电源功率与 ATX 3.x 规范", "status": "ok", "text": f"余量充裕 (满载 {load_ratio}%)"})

    # 3e. Cooler & Case thermal compatibility + strict aesthetic bloat check
    cooling_score = int((TIER_POINTS.get(cooler["tier"], 68) + TIER_POINTS.get(case["tier"], 68)) / 2)
    if cooler["max_w"] < cpu_pl2 * 0.78:
        cooling_score = min(cooling_score, 22)
        compat_checks.append({"name": "散热器解热 vs CPU 满载", "status": "danger", "text": f"压不住 ({cooler['max_w']}W < {cpu_pl2}W)"})
        alerts.append({
            "level": "danger",
            "tag": "致命 · 散热严重不足",
            "title": f"{cooler['input_name'] or cooler['name']}（约 {cooler['max_w']}W）压不住 {cpu['name']}",
            "desc": "满载时 CPU 温度将迅速冲上 95°C+ 触发过热降频，风扇也会持续满转狂啸。",
            "source": "散热解热能力校验"
        })
        optimizations.append({
            "part": "散热器（解决过热降频）",
            "old": f"{cooler['input_name'] or cooler['name']} (¥{cooler['price_cny']})",
            "next": "一线 360 一体式水冷 (¥399)" if cpu_pl2 >= 210 else "利民 PA120 SE 双塔六热管风冷 (¥149)",
            "delta": f"+¥{max(0, (399 if cpu_pl2 >= 210 else 149) - cooler['price_cny'])}",
            "reason": "确保高负载长时间运行不撞温度墙且保持低噪音。"
        })
    else:
        compat_checks.append({"name": "散热器解热与机箱限高", "status": "ok", "text": f"解热充足 ({cooler['max_w']}W ≥ {cpu_pl2}W)"})

    if gpu["length_mm"] > case["max_gpu_mm"]:
        cooling_score = min(cooling_score, 38)
        compat_checks.append({"name": "显卡长度 vs 机箱限长", "status": "danger", "text": f"装不下 ({gpu['length_mm']}mm > {case['max_gpu_mm']}mm)"})
        alerts.append({
            "level": "danger",
            "tag": "致命 · 机箱物理装不下",
            "title": f"显卡预估长度 {gpu['length_mm']}mm 超出机箱限长 {case['max_gpu_mm']}mm",
            "desc": "下单前务必核对具体显卡长度与机箱前部冷排占用空间，建议更换更大空间机箱。",
            "source": "机箱物理尺寸校验"
        })
    elif case["airflow"] == "F" and gpu["tdp_w"] >= 180:
        cooling_score = min(cooling_score, 40)
        strict_penalties += 5
        compat_checks.append({"name": "机箱风道与显卡尺寸", "status": "warn", "text": "前板全封闭闷罐，显卡易积热"})
        alerts.append({
            "level": "warn",
            "tag": "缩水 · 闷罐机箱积热",
            "title": "全封闭前板机箱会明显推高显卡与主板温度 8~12°C",
            "desc": "换百元级网孔进风机箱（如先马朱雀 Air）即可大幅改善温度和噪音。",
            "source": "机箱风道评估"
        })
    elif case["id"] == "case_seaview" and gpu["tdp_w"] >= 250:
        cooling_score = min(cooling_score, 74)
        compat_checks.append({"name": "显卡长度与海景房风道", "status": "warn", "text": "海景房需装满侧/底进风反叶扇"})
    else:
        compat_checks.append({"name": "显卡长度与机箱风道", "status": "ok", "text": f"通过 ({gpu['length_mm']}mm ≤ {case['max_gpu_mm']}mm)"})

    # 3f. SSD & RAM Quality
    storage_score = int((TIER_POINTS.get(ssd["tier"], 68) * 0.6 + TIER_POINTS.get(ram["tier"], 68) * 0.4))
    if ssd["tier"] == "F":
        storage_score = min(storage_score, 22)
        strict_penalties += 5
        alerts.append({
            "level": "warn",
            "tag": "避坑 · 固态硬盘严重缩水",
            "title": f"{ssd['input_name'] or ssd['name']} 为高风险 QLC / 白牌无缓盘",
            "desc": "写满缓存后速度暴跌至机械盘水平且寿命短，绝不能当主力系统盘。",
            "source": "固态主控与颗粒评估"
        })
        optimizations.append({
            "part": "固态硬盘（防掉速掉盘）",
            "old": f"{ssd['input_name'] or ssd['name']} (¥{ssd['price_cny']})",
            "next": "致态 TiPlus7100 2TB 原厂 TLC (¥799)",
            "delta": f"+¥{max(0, 799 - ssd['price_cny'])}",
            "reason": "原厂 TLC 颗粒不抽奖不掉盘，日常与游戏读写稳定耐用。"
        })
    elif ssd["tier"] == "C":
        storage_score = min(storage_score, 52)
        strict_penalties += 4
        alerts.append({
            "level": "warn",
            "tag": "严苛避坑 · 固态存在混料抽奖风险",
            "title": f"{ssd['name']} 存在 TLC/QLC 批次混用抽奖问题",
            "desc": "同价位有铠侠 SD10 / 致态 TiPlus7100 等固定原厂 TLC 方案，完全没必要花钱去抽奖。",
            "source": "固态主控与颗粒评估"
        })

    # 3g. GPU Cooler Gaiban Check
    if gpu["tier"] == "C":
        strict_penalties += 5
        alerts.append({
            "level": "warn",
            "tag": "缩水 · 显卡散热规格偏丐",
            "title": f"{gpu['input_name'] or gpu['name']} 散热规模偏薄，高负载温度与噪音表现差",
            "desc": gpu["comment"],
            "source": "显卡散热规模评估"
        })

    # 4. Prebuilt vs DIY Price Diff Audit (STRICT!)
    diy_total = sum(int(p["price_cny"]) for _, p in matched_list)
    quoted_price = req.quoted_price or extracted_price or diy_total
    assembly_fee = kb.assembly_fee_baseline
    raw_diff = quoted_price - diy_total
    net_premium = raw_diff - assembly_fee
    premium_pct = round((raw_diff / max(diy_total, 1)) * 100, 1)

    if net_premium > 700:
        price_score = 22
        strict_penalties += 6
        price_badge_type = "danger"
        price_badge_text = f"严重溢价 · 扣除装机费仍净贵 ¥{net_premium}"
        price_explain = (
            f"8 大件单独买齐仅约 ¥{diy_total:,}，加上 ¥{assembly_fee} 装机费也只要 ¥{diy_total + assembly_fee:,}，"
            f"当前整机标价高出 ¥{raw_diff:,}（净溢价 ¥{net_premium:,}，溢价率 {premium_pct}%），属于明显的高溢价宰客单，强烈建议自购散件或换店。"
        )
        alerts.append({
            "level": "warn",
            "tag": "严苛审计 · 整机严重溢价",
            "title": f"整机报价 ¥{quoted_price:,} 较 8 大件单买合计（¥{diy_total:,}）贵出 ¥{raw_diff:,}",
            "desc": f"扣除 ¥{assembly_fee} 装机人工费后仍净溢价 ¥{net_premium:,}，性价比严重失血。",
            "source": "整机与散件价差严苛核算"
        })
    elif net_premium > 300:
        price_score = 54
        strict_penalties += 4
        price_badge_type = "warn"
        price_badge_text = f"明显溢价 · 扣除装机费净贵 ¥{net_premium}"
        price_explain = (
            f"整机比单独买散件贵了 ¥{raw_diff:,}（扣除 ¥{assembly_fee} 装机人工费后多掏 ¥{net_premium:,} 品牌/颜值溢价）。"
            f"如果不看重网红售后或外观定制，自己买散件能把这笔钱直接加到显卡或电源上。"
        )
        alerts.append({
            "level": "warn",
            "tag": "严苛挑刺 · 存在明显溢价",
            "title": f"整机扣除装机人工费后仍净贵 ¥{net_premium:,}（较散件 +{premium_pct}%）",
            "desc": "站在纯性价比角度不划算，建议砍价或对照散件表自购。",
            "source": "整机与散件价差严苛核算"
        })
    elif net_premium > 100:
        price_score = 74
        price_badge_type = "info"
        price_badge_text = f"小幅溢价 · 净贵 ¥{net_premium}"
        price_explain = (
            f"整机比单买散件贵 ¥{raw_diff:,}，扣除 ¥{assembly_fee} 装机费后净多出 ¥{net_premium:,}，属于可接受但谈不上高性价比的区间。"
        )
    elif raw_diff < -550:
        price_score = 58
        strict_penalties += 4
        price_badge_type = "warn"
        price_badge_text = f"低于散件底价 ¥{abs(raw_diff)} · 严防矿卡/翻新/特供缩水"
        price_explain = (
            f"整机标价居然比全网单独购买散件参考价还低 ¥{abs(raw_diff):,}！商业没有慈善，"
            f"请务必核实是否叠加了平台国补/大额券，否则高度警惕二手翻新、矿卡或偷换特供缩水版配件。"
        )
        alerts.append({
            "level": "warn",
            "tag": "低价预警 · 显著低于散件成本",
            "title": f"整机报价比散件参考价低 ¥{abs(raw_diff):,}，须严防翻新或缩水偷换",
            "desc": "除官方国补/平台补贴外，远低于散件价的整机务必要求原盒随寄并查验通电时间与序列号。",
            "source": "整机与散件价差严苛核算"
        })
    else:
        price_score = 92
        price_badge_type = "good"
        price_badge_text = f"差价公道 · 仅比散件多 ¥{max(0, raw_diff)}" if raw_diff >= 0 else f"实惠好价 · 比散件省 ¥{abs(raw_diff)}"
        price_explain = (
            f"8 大件单买合计约 ¥{diy_total:,}，当前整机报价 ¥{quoted_price:,}，差价控制在合理装机人工与整机质保范围内，直接买整机省心不亏。"
        )

    # 4.5 Optional User Budget Audit (预算契合度与花钱效率审计!)
    scenario_label = _resolve_scenario_label(req.scenario, req.custom_scenario)
    profile = _scenario_profile(req.scenario, req.custom_scenario)
    budget_audit: Optional[Dict[str, Any]] = None
    if req.user_budget and req.user_budget > 0:
        b = int(req.user_budget)
        over = quoted_price - b
        over_pct = round((over / b) * 100, 1)
        expected_gpu = _expected_gpu_tier_for_budget(b, profile)
        gpu_under_budget_tier = bool(
            expected_gpu and (gpu["gaming_score"] < expected_gpu["min_score"] or gpu["vram_gb"] < expected_gpu["min_vram"])
        )

        if over > max(500, int(b * 0.08)):
            price_score = max(18, price_score - 22)
            strict_penalties += 5
            b_status = "danger"
            b_badge = f"严重超预算 +¥{over:,} (+{over_pct}%)"
            b_explain = (
                f"你的心理预算是 ¥{b:,}，当前方案报价 ¥{quoted_price:,}，已超支 ¥{over:,}（+{over_pct}%）。"
                f"站在预算控制角度直接不及格，必须削减非核心外观件（如海景房/高价水冷）或下调溢价配件，把总价拉回 ¥{b:,} 内。"
            )
            alerts.append({
                "level": "warn",
                "tag": "预算超支 · 超出心理预算",
                "title": f"整机报价 ¥{quoted_price:,} 超出你的心理预算（¥{b:,}）达 ¥{over:,}",
                "desc": "建议先砍掉多余溢价与外观开销，优先保住同预算内的显卡与电源档位。",
                "source": "预算性价比审查"
            })
        elif over > 0:
            price_score = max(30, price_score - 10)
            b_status = "warn"
            b_badge = f"小幅超预算 +¥{over:,} (+{over_pct}%)"
            b_explain = (
                f"当前方案比你的心理预算 ¥{b:,} 超出 ¥{over:,}，可以通过小幅调整电源品牌或机箱轻松压回预算内。"
            )
        elif gpu_under_budget_tier and expected_gpu:
            price_score = max(32, price_score - 18)
            strict_penalties += 5
            b_status = "warn"
            b_badge = f"预算内但显卡档位偏低（花钱效率差）"
            b_explain = (
                f"虽然总价在你的 ¥{b:,} 预算内，但你的预算完全够上到「{expected_gpu['example']}」，"
                f"当前仅给到 {gpu['name']}（{gpu['vram_gb']}GB 显存），说明大量预算被溢价、外观件或失衡搭配浪费了！"
            )
            alerts.append({
                "level": "warn",
                "tag": "严苛审计 · 预算花钱效率偏低",
                "title": f"¥{b:,} 预算下只配到 {gpu['name']}，显卡档位明显低于同预算应有水准",
                "desc": f"同预算完全应该上到 {expected_gpu['example']}，不要把预算浪费在低性价比配件或商家溢价上。",
                "source": "预算性价比审查"
            })
        else:
            remain = b - quoted_price
            b_status = "good"
            b_badge = f"贴合预算 · 结余 ¥{remain:,}" if remain >= 150 else "精准命中预算"
            b_explain = (
                f"整机总价 ¥{quoted_price:,} 完美控制在你的 ¥{b:,} 预算内"
                + (f"（还结余 ¥{remain:,}，可用于加购 2TB 固态或延长质保）" if remain >= 300 else "，预算利用率很扎实")
                + "。"
            )

        budget_audit = {
            "user_budget": b,
            "diff_from_budget": over,
            "diff_pct": over_pct,
            "status": b_status,
            "badge": b_badge,
            "explain": b_explain,
        }

    # 5. Strict Scenario Balance & Aesthetic Bloat Audit
    balance_score = 88
    gpu_share = gpu["price_cny"] / max(diy_total, 1)
    aesthetic_cost = cooler["price_cny"] + case["price_cny"]

    # Aesthetic bloat check: 360 AIO on <=95W CPU while GPU is weak
    if cooler.get("is_aio360") and cpu_pl2 <= 105 and gpu["gaming_score"] < 85 and profile != "office":
        balance_score -= 12
        strict_penalties += 4
        alerts.append({
            "level": "warn",
            "tag": "严苛挑刺 · 面子工程挤占性能预算",
            "title": f"{cpu['name']} 满载仅 {cpu_pl2}W 却配 360 水冷，显卡反而在中低档位妥协",
            "desc": "百元风冷就能轻松压住这颗 CPU，省下 360 水冷与海景房的 ¥400~600 直接贴到显卡上，游戏帧率提升立竿见影。",
            "source": "预算分配严苛审计"
        })

    if profile in ("gaming2k", "gaming4k") and gpu_share < 0.36 and diy_total >= 5500:
        balance_score -= 14
        strict_penalties += 4
        alerts.append({
            "level": "warn",
            "tag": "严苛挑刺 · 显卡预算占比偏低",
            "title": f"游戏整机显卡成本占比仅 {round(gpu_share * 100)}%（健康线建议 ≥40%）",
            "desc": "游戏体验的第一决定因素是显卡，这套配置把过多预算花在了非核心配件上，实际游戏性价比打折扣。",
            "source": "预算分配严苛审计"
        })

    if profile == "ai":
        if gpu["vram_gb"] < 16:
            balance_score -= 28
            strict_penalties += 5
            alerts.append({
                "level": "warn",
                "tag": "场景硬伤 · 显存严重偏小",
                "title": f"针对「{scenario_label}」，当前 {gpu['vram_gb']}GB 显存完全不够用",
                "desc": "本地跑 14B~32B 大模型或 AI 绘图至少 16GB 起步，重度 32B 推荐 24GB 显存卡与 64GB 内存。",
                "source": "场景算力严苛评估"
            })
        if ram["gb"] < 32:
            balance_score -= 15
    elif profile == "gaming4k":
        if gpu["vram_gb"] < 16 or gpu["gaming_score"] < 85:
            balance_score -= 22
            strict_penalties += 4
            alerts.append({
                "level": "warn",
                "tag": "场景不足 · 4K 显存/算力吃紧",
                "title": f"针对「{scenario_label}」，{gpu['name']}（{gpu['vram_gb']}GB）难以稳跑 4K 高画质",
                "desc": "4K 3A 游戏强烈建议 16GB 显存起步（RTX 5070 Ti / 5080 / 9070 XT 级别）。",
                "source": "场景算力严苛评估"
            })
    elif profile == "gaming2k":
        if gpu["vram_gb"] <= 8 and quoted_price >= 5500:
            balance_score -= 14
            strict_penalties += 4
            alerts.append({
                "level": "warn",
                "tag": "严苛挑刺 · 2K 场景 8GB 显存捉襟见肘",
                "title": f"针对「{scenario_label}」，{gpu['name']} 仅 8GB 显存，新款 3A 高纹理易爆显存",
                "desc": "预算到 5.5K~7K 档强烈建议选 12GB/16GB 显存卡（如 RTX 5060 Ti 16G / 5070 / RX 7800 XT）。",
                "source": "场景算力严苛评估"
            })
        gap = abs(cpu["gaming_score"] - gpu["gaming_score"])
        if gap > 22:
            balance_score -= min(24, gap - 15)
    elif profile == "creator":
        if cpu["prod_score"] < 75 or ram["gb"] < 32:
            balance_score -= 16
        if not ssd.get("has_dram") and quoted_price >= 12000:
            storage_score = min(storage_score, 78)

    if not alerts:
        alerts.append({
            "level": "good",
            "tag": "严苛认证 · 挑不出硬伤的标杆搭配",
            "title": "通过全部严苛审查：供电、电源、颗粒、预算分配与差价均达高标准",
            "desc": f"针对「{scenario_label}」场景，8 大核心配件无一处缩水或明显溢价，是真正经得起推敲的优质方案。",
            "source": "严苛综合评估"
        })

    # 6. Overall Strict Weighted Score & Verdict
    fatal_count = sum(1 for a in alerts if a["level"] == "danger")
    f_part_count = sum(1 for _, p in matched_list if p["tier"] == "F")

    raw_overall = (
        balance_score * 0.22
        + vrm_score * 0.20
        + psu_score * 0.22
        + cooling_score * 0.11
        + storage_score * 0.09
        + price_score * 0.16
    )
    overall_score = int(max(12, min(96, round(raw_overall - fatal_count * 10 - min(strict_penalties, 22) * 0.65))))

    if fatal_count >= 2 or overall_score < 50:
        verdict = "存在致命暗坑 · 强烈不建议购买"
        verdict_type = "danger"
        verdict_sub = f"检出 {fatal_count} 项致命硬伤 · {f_part_count} 件避坑雷品，直接退回重配"
    elif fatal_count == 1 or overall_score < 68:
        verdict = "短板或溢价明显 · 必须改配后再买"
        verdict_type = "warn"
        verdict_sub = "存在硬伤、严重缩水或花钱效率低问题，不建议照单直买"
    elif overall_score >= 86:
        verdict = "硬核标杆 · 严苛审查全项过关"
        verdict_type = "good"
        verdict_sub = "0 致命硬伤 · 用料扎实、差价公道、几乎挑不出毛病"
    elif overall_score >= 76:
        verdict = "整体稳健 · 仍有细节可抠"
        verdict_type = "info"
        verdict_sub = "无致命雷区，但在性价比或局部用料上还有优化空间"
    else:
        verdict = "勉强及格 · 存在明显妥协项"
        verdict_type = "warn"
        verdict_sub = "能用但不算划算，建议对照下方挑刺项逐条优化"

    if not optimizations:
        optimizations.append({
            "part": "核心用料已通过严苛基准",
            "old": f"当前总价 ¥{quoted_price:,}",
            "next": "无需强制换件，按需微调存储容量或外观即可",
            "delta": "¥0",
            "reason": "供电、电源、颗粒、兼容性与预算分配均达到严苛高标准。"
        })

    # 7. Strict, blunt expert summary
    warn_count = sum(1 for a in alerts if a["level"] == "warn")
    budget_note = f" 相对你的心理预算 ¥{req.user_budget:,}，{budget_audit['badge']}。" if budget_audit else ""
    summary = (
        f"【严苛模式结论】针对「{scenario_label}」，综合打分 {overall_score}/100。"
        f"主板（{mobo['name']}）为「{mobo['tier_label']}」，电源（{psu['name']}）为「{psu['tier_label']}」；"
        f"8 大件散件参考总价约 ¥{diy_total:,}，与整机标价 ¥{quoted_price:,} 相差 {raw_diff:+,} 元。{budget_note}"
    )
    if fatal_count > 0:
        summary += f" 共揪出 {fatal_count} 项致命硬伤、{warn_count} 项挑刺警告，绝不建议按原单直接掏钱。"
    elif warn_count > 0:
        summary += f" 虽无致命炸机硬伤，但仍有 {warn_count} 处明显的缩水/溢价/分配失衡问题，按苛刻标准算不上完美，建议先改再买。"
    else:
        summary += " 8 大件用料扎实且价格透明，没有花冤枉钱，是少见的经得起拆解推敲的良心配置。"

    llm = BYOKLLMClient(req.api_config)
    if llm.enabled:
        llm_prompt = (
            "你是一位极其严苛、客观、绝不和稀泥的硬核电脑硬件拆解评测专家（类似专业硬件实验室主编）。"
            "请完全基于下方已经算出的真实评估数据，用 3~4 句直白犀利的中文给出总评："
            "该夸就夸，只要存在任何缩水、溢价、预算浪费在颜值上、或超预算问题，必须毫不留情直接点破，绝不编造数据。"
        )
        parts_line = ", ".join(f"{c}:{p['name']}({p['tier']}·{p['tier_label']})" for c, p in matched_list)
        b_line = f"用户心理预算：¥{req.user_budget}（{budget_audit['badge']}）\n" if budget_audit else ""
        facts = (
            f"目标场景：{scenario_label}\n综合分：{overall_score}/100\n整机标价：¥{quoted_price}，散件参考合计：¥{diy_total}（差价 {raw_diff:+}）\n"
            f"{b_line}配件：{parts_line}\n"
            f"检出问题：{'；'.join(a['title'] for a in alerts)}"
        )
        ai_summary = await llm.chat_text(llm_prompt, [{"role": "user", "content": facts}], temperature=0.25, max_tokens=280)
        if ai_summary and len(ai_summary.strip()) > 20:
            summary = ai_summary.strip()

    # 8. Build rich parts detail output
    parts_output = []
    for cat, p in matched_list:
        chips = []
        for s in p.get("specs", []):
            is_bad = any(k in s for k in ["无VRM", "无马甲", "分立MOS", "QLC", "避坑", "双管正激", "无原生", "无缓", "无网孔", "积热", "偏热", "掉盘", "抽奖", "混用", "253W", "未写明"])
            is_ok = (not is_bad) and p["tier"] in ("S", "A")
            chips.append({"t": s, "bad": is_bad, "ok": is_ok})

        details: Dict[str, str] = {}
        if cat == "主板":
            details = {
                "芯片组/接口": f"{p['chipset']} ({p['socket']})",
                "供电规格": p["vrm_spec"],
                "持续带载上限": f"约 {p['vrm_max_w']}W",
                "散热与板层": f"{'完整散热装甲' if p['has_vrm_heatsink'] else '无/简陋马甲'} · {p['pcb_layers']}层 PCB · {p['m2_slots']}× M.2",
            }
        elif cat == "电源":
            details = {
                "额定与规范": f"{p['wattage']}W / {'支持 ATX 3.x (原生12V-2x6)' if p['atx3'] else '非 ATX 3.0 规范'}",
                "安全评级": f"{p['spl_tier']} · {p['pplp_grade']}",
                "内部架构": p["topology"],
                "电容与质保": f"{p['capacitor']} · 质保 {p['warranty_years']} 年",
            }
        elif cat == "固态硬盘":
            details = {
                "容量与颗粒": f"{p['capacity_tb']:g}TB · {p['nand']}",
                "独立缓存": "有独立 DRAM 缓存" if p["has_dram"] else "无独立缓存 / HMB",
                "换料掉速风险": p["swap_risk"],
            }
        elif cat == "显卡":
            details = {
                "显存与功耗": f"{p['vram_gb']}GB 显存 · TDP {p['tdp_w']}W",
                "预估长度": f"约 {p['length_mm']}mm",
                "供电需求": "推荐原生 ATX 3.x 12V-2x6" if p.get("needs_atx3") else "常规 8-Pin 供电即可",
            }
        elif cat == "CPU":
            details = {
                "平台接口": p["socket"],
                "满载/游戏功耗": f"满载 {p['pl2_w']}W / 游戏约 {p['gaming_w']}W",
                "内存支持": " / ".join(p["ddr_support"]),
            }
        elif cat == "内存":
            details = {"代际与容量": f"{p['gb']}GB {p['ddr']}"}
        elif cat == "散热器":
            details = {"解热能力": f"约 {p['max_w']}W", "高度/形态": "360 一体水冷" if p["is_aio360"] else f"风冷高约 {p['height_mm']}mm"}
        elif cat == "机箱":
            details = {"物理兼容": f"显卡限长 {p['max_gpu_mm']}mm / 风冷限高 {p['max_cooler_mm']}mm", "风道表现": f"评级 {p['airflow']}"}

        parts_output.append({
            "cat": cat,
            "name": p["input_name"] or p["name"],
            "matched_name": p["name"],
            "matched": p.get("matched", True),
            "price": int(p["price_cny"]),
            "tier": p["tier"],
            "tier_label": p["tier_label"],
            "chips": chips,
            "comment": p["comment"],
            "details": details,
            "advice": p.get("advice", p["comment"]),
        })

    return {
        "id": f"audit_{uuid.uuid4().hex[:8]}",
        "title": req.title or "整机评估方案",
        "source_label": req.source_label or "手动输入",
        "scenario": req.scenario,
        "custom_scenario": req.custom_scenario,
        "scenario_label": scenario_label,
        "user_budget": req.user_budget,
        "slots": slots_dict,
        "raw_text": req.raw_text or "\n".join(f"{c}：{p['name']}" for c, p in zip(["CPU", "主板", "显卡", "内存", "固态", "电源", "散热", "机箱"], parts_output)),
        "score": overall_score,
        "verdict": verdict,
        "verdict_type": verdict_type,
        "verdict_sub": verdict_sub,
        "summary": summary,
        "power": {
            "load_watts": load_watts,
            "peak_watts": peak_watts,
            "psu_watts": psu_watts,
            "recommended_psu_w": recommended_psu_w,
            "load_ratio": load_ratio,
            "peak_overflow": peak_watts > psu_watts,
        },
        "price_audit": {
            "quoted_price": quoted_price,
            "diy_total": diy_total,
            "raw_diff": raw_diff,
            "premium_pct": premium_pct,
            "assembly_fee_baseline": assembly_fee,
            "net_premium": net_premium,
            "badge_type": price_badge_type,
            "badge_text": price_badge_text,
            "explain": price_explain,
        },
        "budget_audit": budget_audit,
        "radar": [
            {"label": "性能均衡", "val": int(max(12, min(96, balance_score)))},
            {"label": "主板供电", "val": int(max(12, min(96, vrm_score)))},
            {"label": "电源安全", "val": int(max(12, min(96, psu_score)))},
            {"label": "散热兼容", "val": int(max(12, min(96, cooling_score)))},
            {"label": "存储体质", "val": int(max(12, min(96, storage_score)))},
            {"label": "价格性价比", "val": int(max(12, min(96, price_score)))},
        ],
        "alerts": alerts,
        "parts": parts_output,
        "compat_checks": compat_checks,
        "optimizations": optimizations,
        "fatal_count": fatal_count,
        "f_part_count": f_part_count,
    }

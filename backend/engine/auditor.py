import math
import uuid
from typing import Any, Dict, List, Optional

from backend.engine.kb_loader import HardwareKB
from backend.engine.parser import parse_build_with_optional_llm
from backend.llm_client import BYOKLLMClient
from backend.models import AuditRequest, BuildSlots

SCENARIO_LABELS = {
    "gaming2k": "2K 高刷 3A / 网游",
    "gaming4k": "4K 光追 3A 游戏",
    "ai": "本地 AI 大模型 / 深度学习",
    "creator": "剪辑 / 3D 渲染生产力",
    "office": "日常办公 / 静音家用",
}

TIER_POINTS = {"S": 97, "A": 89, "B": 76, "C": 55, "F": 20}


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

    # 3. Compatibility & Gaiban Checks
    alerts: List[Dict[str, Any]] = []
    compat_checks: List[Dict[str, Any]] = []
    optimizations: List[Dict[str, Any]] = []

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
        compat_checks.append({"name": "CPU 与主板接口", "status": "warn", "text": "建议人工复核具体插槽"})

    # 3b. Motherboard VRM vs CPU PL2
    vrm_max = int(mobo.get("vrm_max_w", 160))
    cpu_pl2 = int(cpu.get("pl2_w", 120))
    vrm_score = TIER_POINTS.get(mobo["tier"], 70)
    if vrm_max < cpu_pl2 * 0.72:
        vrm_score = min(vrm_score, 22)
        compat_checks.append({"name": "主板供电 (VRM) 带载能力", "status": "danger", "text": f"严重不足 ({vrm_max}W < {cpu_pl2}W)"})
        alerts.append({
            "level": "danger",
            "tag": "致命 · 主板供电严重缩水",
            "title": f"{mobo['name']} 带 {cpu['name']}（满载 {cpu_pl2}W）必撞温度墙降频",
            "desc": f"该主板供电规格为「{mobo['vrm_spec']}」，持续带载上限仅约 {vrm_max}W，且{'有' if mobo.get('has_vrm_heatsink') else '缺乏完整'}供电散热装甲。强带高功耗处理器会导致严重降频，性能损失可达 25%~40%。",
            "source": "主板供电规格评估"
        })
        rec_mb = "微星 MAG B760M 迫击炮 II DDR5 (¥1199)" if cpu["socket"] == "LGA1700" else "微星 MAG B650M 迫击炮 WIFI (¥1149)"
        optimizations.append({
            "part": "主板（解决供电过热降频）",
            "old": f"{mobo['input_name'] or mobo['name']} (¥{mobo['price_cny']})",
            "next": rec_mb,
            "delta": f"+¥{max(0, 1149 - mobo['price_cny'])}",
            "reason": "升级至 12 相以上 DrMOS + 全覆盖散热装甲，确保处理器满血稳定释放。"
        })
    elif vrm_max < cpu_pl2:
        vrm_score = min(vrm_score, 58)
        compat_checks.append({"name": "主板供电 (VRM) 带载能力", "status": "warn", "text": f"满载偏紧 ({vrm_max}W / {cpu_pl2}W)"})
        alerts.append({
            "level": "warn",
            "tag": "注意 · 主板供电余量偏紧",
            "title": f"{mobo['name']} 满载带 {cpu['name']} 略吃力",
            "desc": f"日常轻负载与游戏可用，但长时间全核渲染/烤机可能触碰供电墙，建议保证机箱风道通畅或小幅升级主板。",
            "source": "主板供电规格评估"
        })
    else:
        compat_checks.append({"name": "主板供电 (VRM) 带载能力", "status": "ok", "text": f"余量充足 ({vrm_max}W ≥ {cpu_pl2}W)"})

    # 3c. RAM DDR compatibility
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

    # 3d. PSU Safety & ATX 3.x & Headroom
    psu_score = TIER_POINTS.get(psu["tier"], 70)
    if psu["tier"] == "F":
        psu_score = 20
        compat_checks.append({"name": "电源安全等级与接口", "status": "danger", "text": f"{psu['tier_label']} · 高危避坑"})
        alerts.append({
            "level": "danger",
            "tag": "致命 · 电源高危雷品",
            "title": f"{psu['input_name'] or psu['name']} 存在严重安全与断电隐患",
            "desc": f"当前电源属于「{psu['spl_tier']}」，架构为「{psu['topology']}」。电源是整机安全底线，绝不能在电源上省钱，否则极端情况会连带损坏显卡与主板。",
            "source": "电源安全等级评估"
        })
        rec_psu = "先马 XP850 V3 ATX3.1 金牌全模组 (¥569)" if recommended_psu_w <= 850 else "振华 LEADEX VII PRO 1000W ATX3.1 (¥1099)"
        optimizations.append({
            "part": "电源（消除整机安全炸弹）",
            "old": f"{psu['input_name'] or psu['name']} (¥{psu['price_cny']})",
            "next": rec_psu,
            "delta": f"+¥{max(0, (569 if recommended_psu_w <= 850 else 1099) - psu['price_cny'])}",
            "reason": "升级主动 PFC + LLC + DC-DC 金牌全模组与原生 12V-2x6 接口，守住整机安全底线。"
        })
    elif peak_watts > psu_watts or (gpu.get("needs_atx3") and not psu.get("atx3") and gpu["tdp_w"] >= 250):
        psu_score = min(psu_score, 48)
        reason_txt = f"峰值 {peak_watts}W 超过电源 {psu_watts}W" if peak_watts > psu_watts else "缺少原生 12V-2x6 (ATX 3.x) 接口"
        compat_checks.append({"name": "电源功率与 ATX 3.x 规范", "status": "warn", "text": reason_txt})
        alerts.append({
            "level": "warn",
            "tag": "风险 · 电源余量或接口不足",
            "title": f"{psu_watts}W 电源带当前整机（峰值约 {peak_watts}W）余量偏紧",
            "desc": f"建议升级至 ≥{recommended_psu_w}W 的 ATX 3.0/3.1 金牌电源，避免高负载游戏瞬时功耗尖峰触发黑屏重启。",
            "source": "瞬时功耗峰值校验"
        })
    else:
        compat_checks.append({"name": "电源功率与 ATX 3.x 规范", "status": "ok", "text": f"余量充裕 (满载 {load_ratio}%)"})

    # 3e. Cooler & Case thermal compatibility
    cooling_score = int((TIER_POINTS.get(cooler["tier"], 75) + TIER_POINTS.get(case["tier"], 75)) / 2)
    if cooler["max_w"] < cpu_pl2 * 0.72:
        cooling_score = min(cooling_score, 30)
        compat_checks.append({"name": "散热器解热 vs CPU 满载", "status": "danger", "text": f"压不住 ({cooler['max_w']}W < {cpu_pl2}W)"})
        alerts.append({
            "level": "danger",
            "tag": "致命 · 散热严重不足",
            "title": f"{cooler['input_name'] or cooler['name']}（约 {cooler['max_w']}W）压不住 {cpu['name']}",
            "desc": f"满载时 CPU 温度将迅速冲上 95°C+ 触发过热降频，风扇也会持续满转狂啸。",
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
        cooling_score = min(cooling_score, 45)
        compat_checks.append({"name": "显卡长度 vs 机箱限长", "status": "danger", "text": f"装不下 ({gpu['length_mm']}mm > {case['max_gpu_mm']}mm)"})
        alerts.append({
            "level": "danger",
            "tag": "致命 · 机箱物理装不下",
            "title": f"显卡预估长度 {gpu['length_mm']}mm 超出机箱限长 {case['max_gpu_mm']}mm",
            "desc": "下单前务必核对具体显卡长度与机箱前部冷排占用空间，建议更换更大空间机箱。",
            "source": "机箱物理尺寸校验"
        })
    elif case["airflow"] == "F" and gpu["tdp_w"] >= 220:
        cooling_score = min(cooling_score, 48)
        compat_checks.append({"name": "机箱风道与显卡尺寸", "status": "warn", "text": "前板全封闭闷罐，显卡易积热"})
        alerts.append({
            "level": "warn",
            "tag": "缩水 · 闷罐机箱积热",
            "title": "全封闭前板机箱会明显推高显卡与主板温度",
            "desc": "中高功耗独显放在闷罐机箱里温度通常会高 8~12°C，建议换为网孔前面板高风道机箱（百元级先马朱雀 Air 即可显著改善）。",
            "source": "机箱风道评估"
        })
    else:
        compat_checks.append({"name": "显卡长度与机箱风道", "status": "ok", "text": f"通过 ({gpu['length_mm']}mm ≤ {case['max_gpu_mm']}mm)"})

    # 3f. SSD & RAM Quality
    storage_score = int((TIER_POINTS.get(ssd["tier"], 75) * 0.6 + TIER_POINTS.get(ram["tier"], 75) * 0.4))
    if ssd["tier"] == "F":
        storage_score = min(storage_score, 32)
        alerts.append({
            "level": "warn",
            "tag": "避坑 · 固态硬盘缩水风险",
            "title": f"{ssd['input_name'] or ssd['name']} 为高风险 QLC / 白牌无缓盘",
            "desc": "写满缓存后速度会断崖暴跌且寿命偏短，建议加一两百元换成致态 TiPlus7100 或铠侠 SD10 原厂 TLC 盘。",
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
        alerts.append({
            "level": "warn",
            "tag": "注意 · 固态存在混料抽奖风险",
            "title": f"{ssd['name']} 不同批次存在 TLC/QLC 混用情况",
            "desc": "同价位优先选择颗粒固定的原厂盘（如铠侠 SD10 / 致态 TiPlus7100）。",
            "source": "固态主控与颗粒评估"
        })

    # 3g. GPU Cooler Gaiban Check
    if gpu["tier"] == "C":
        alerts.append({
            "level": "warn",
            "tag": "缩水 · 显卡散热规格偏丐",
            "title": f"{gpu['input_name'] or gpu['name']} 散热规模偏薄",
            "desc": gpu["comment"],
            "source": "显卡散热规模评估"
        })

    # 4. Prebuilt vs DIY Price Diff Audit
    diy_total = sum(int(p["price_cny"]) for _, p in matched_list)
    quoted_price = req.quoted_price or extracted_price or diy_total
    assembly_fee = kb.assembly_fee_baseline
    raw_diff = quoted_price - diy_total
    net_premium = raw_diff - assembly_fee
    premium_pct = round((raw_diff / max(diy_total, 1)) * 100, 1)

    if net_premium > 800:
        price_score = 28
        price_badge_type = "danger"
        price_badge_text = f"严重溢价 · 扣除装机费仍净贵 ¥{net_premium}"
        price_explain = (
            f"单独买齐这 8 大件散件大约只需 ¥{diy_total:,}，即便再花 ¥{assembly_fee} 找本地师傅上门装机，"
            f"也比当前整机报价便宜 ¥{net_premium:,}。明显属于高溢价方案，建议自购散件或更换店铺。"
        )
        alerts.append({
            "level": "warn",
            "tag": "严重溢价 · 整机比散件贵太多",
            "title": f"整机报价 ¥{quoted_price:,} 较 8 大件单买合计（¥{diy_total:,}）贵出 ¥{raw_diff:,}",
            "desc": f"扣除合理装机与质保成本 ¥{assembly_fee} 后仍净溢价 ¥{net_premium:,}（溢价率 {premium_pct}%），性价比偏低。",
            "source": "整机与散件价差核算"
        })
    elif net_premium > 350:
        price_score = 62
        price_badge_type = "warn"
        price_badge_text = f"轻度溢价 · 净贵 ¥{net_premium}"
        price_explain = (
            f"整机比单独购买散件贵了 ¥{raw_diff:,}（扣除 ¥{assembly_fee} 装机人工费后多出 ¥{net_premium:,}），"
            f"如果店铺提供靠谱上门售后且懒得折腾尚可接受，追求性价比建议砍价或自购散件。"
        )
    elif raw_diff < -500:
        price_score = 65
        price_badge_type = "warn"
        price_badge_text = f"低于散件底价 ¥{abs(raw_diff)} · 警惕翻新/矿卡"
        price_explain = (
            f"整机标价居然比全网单独购买散件还便宜 ¥{abs(raw_diff):,}！硬件行业没有慈善家，"
            f"遇到明显低于散件成本的整机，务必警惕二手矿卡、拆机散片、或偷换杂牌电源/固态。"
        )
        alerts.append({
            "level": "warn",
            "tag": "低价预警 · 远低于散件成本",
            "title": f"整机报价比散件参考价低 ¥{abs(raw_diff):,}，需严防翻新或缩水偷换",
            "desc": "下单前务必要求商家书面写明每一件具体品牌型号，到手后检查显卡金手指、固态通电次数与质保序列号。",
            "source": "整机与散件价差核算"
        })
    else:
        price_score = 92
        price_badge_type = "good"
        price_badge_text = f"差价公道 · 仅比散件多 ¥{max(0, raw_diff)}" if raw_diff >= 0 else f"实惠好价 · 比散件省 ¥{abs(raw_diff)}"
        price_explain = (
            f"8 大件单独购买合计约 ¥{diy_total:,}，当前整机报价 ¥{quoted_price:,}，差价在合理装机人工与整机质保范围内，"
            f"省去分批收快递和自己排障的麻烦，直接买整机很划算。"
        )

    # 5. Scenario Balance Score
    scenario_label = _resolve_scenario_label(req.scenario, req.custom_scenario)
    profile = _scenario_profile(req.scenario, req.custom_scenario)
    balance_score = 88
    if profile == "ai":
        if gpu["vram_gb"] < 16:
            balance_score -= 22
            alerts.append({
                "level": "warn",
                "tag": "场景不匹配 · 显存偏小",
                "title": f"针对「{scenario_label}」，当前 {gpu['vram_gb']}GB 显存较紧张",
                "desc": "本地运行 14B~32B 大模型或 AI 绘图强烈建议 16GB 起步，重度 32B 推荐 24GB 显存卡与 64GB 内存。",
                "source": "场景算力匹配评估"
            })
        if ram["gb"] < 32:
            balance_score -= 12
    elif profile == "gaming4k":
        if gpu["vram_gb"] < 16 or gpu["gaming_score"] < 85:
            balance_score -= 18
            alerts.append({
                "level": "warn",
                "tag": "场景提醒 · 4K 显卡压力大",
                "title": f"针对「{scenario_label}」，当前显卡在 4K 高画质下压力偏大",
                "desc": "4K 3A 游戏建议至少 16GB 显存（RTX 5070 Ti / 5080 / 9070 XT 级别）以获得流畅帧率。",
                "source": "场景算力匹配评估"
            })
    elif profile == "creator":
        if cpu["prod_score"] < 75 or ram["gb"] < 32:
            balance_score -= 14
    else:
        # Gaming 2K / General balance check: avoid huge CPU vs GPU mismatch
        gap = abs(cpu["gaming_score"] - gpu["gaming_score"])
        if gap > 25:
            balance_score -= min(24, gap - 18)

    if not alerts:
        alerts.append({
            "level": "good",
            "tag": "综合认证 · 用料均衡无硬伤",
            "title": "8 大核心配件均在合理梯队，主板供电与电源守住底线",
            "desc": f"针对「{scenario_label}」场景，这套配置性能释放、兼容性与价格均表现稳健，可直接作为选购基准。",
            "source": "整机综合评估"
        })

    # 6. Overall Weighted Score & Verdict
    fatal_count = sum(1 for a in alerts if a["level"] == "danger")
    f_part_count = sum(1 for _, p in matched_list if p["tier"] == "F")

    raw_overall = (
        balance_score * 0.22
        + vrm_score * 0.20
        + psu_score * 0.22
        + cooling_score * 0.12
        + storage_score * 0.10
        + price_score * 0.14
    )
    overall_score = int(max(15, min(98, round(raw_overall - fatal_count * 7))))

    if fatal_count >= 2 or overall_score < 55:
        verdict = "存在致命暗坑 · 强烈不建议购买"
        verdict_type = "danger"
        verdict_sub = f"发现 {fatal_count} 项致命硬伤 · {f_part_count} 件避坑雷品"
    elif fatal_count == 1 or overall_score < 74:
        verdict = "存在明显短板 · 建议改配后再买"
        verdict_type = "warn"
        verdict_sub = f"存在 {fatal_count} 项硬伤或缩水项，按下方建议替换即可避坑"
    elif overall_score >= 88:
        verdict = "高度均衡 · 零暗坑放心入手"
        verdict_type = "good"
        verdict_sub = "核心用料扎实 · 兼容性与价差均表现优秀"
    else:
        verdict = "务实可用 · 细节小调更佳"
        verdict_type = "info"
        verdict_sub = "无致命硬伤 · 适合当前预算，可按需微调"

    if not optimizations:
        optimizations.append({
            "part": "整体方案已非常均衡",
            "old": f"当前总价 ¥{quoted_price:,}",
            "next": "无需强制换件，按个人外观/静音偏好微调即可",
            "delta": "¥0",
            "reason": "主板供电、电源安全等级与固态颗粒均已过关。"
        })

    # 7. Default concise expert summary (and optional BYOK LLM personalization for custom scenarios)
    summary = (
        f"针对「{scenario_label}」场景，本套配置综合评分 {overall_score} 分。"
        f"主板（{mobo['name']}）供电评估为「{mobo['tier_label']}」，电源（{psu['name']}）安全评估为「{psu['tier_label']}」；"
        f"8 大件单独购买参考价约 ¥{diy_total:,}，与整机标价 ¥{quoted_price:,} 差额 {raw_diff:+,} 元。"
    )
    if fatal_count > 0:
        summary += f" 重点提醒：检出 {fatal_count} 项致命硬伤，务必先按整改方案替换高危配件后再下单。"
    else:
        summary += " 整套搭配没有致命缩水坑，兼顾了性能释放与长期稳定性。"

    llm = BYOKLLMClient(req.api_config)
    if llm.enabled:
        llm_prompt = (
            "你是资深电脑硬件拆解与装机评估专家。请根据下方已经核算完成的真实硬件评估结果，"
            "用 3~4 句通俗、直白、一针见血的中文写一段总评（不要编造任何未给出的型号或价格，重点结合用户目标场景点评主板/电源是不是丐版以及整机买还是散件买更划算）。"
        )
        parts_line = ", ".join(f"{c}:{p['name']}({p['tier']}·{p['tier_label']})" for c, p in matched_list)
        facts = (
            f"目标场景：{scenario_label}\n综合分：{overall_score}\n整机标价：¥{quoted_price}，散件参考合计：¥{diy_total}（差价 {raw_diff:+}）\n"
            f"配件：{parts_line}\n"
            f"主要问题：{'；'.join(a['title'] for a in alerts)}"
        )
        ai_summary = await llm.chat_text(llm_prompt, [{"role": "user", "content": facts}], temperature=0.35, max_tokens=260)
        if ai_summary and len(ai_summary.strip()) > 20:
            summary = ai_summary.strip()

    # 8. Build rich parts detail output
    parts_output = []
    for cat, p in matched_list:
        chips = []
        for s in p.get("specs", []):
            is_bad = any(k in s for k in ["无VRM", "无马甲", "分立MOS", "QLC", "避坑", "双管正激", "无原生", "无缓", "无网孔", "积热", "偏热", "掉盘", "抽奖", "混用", "253W"])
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
        "radar": [
            {"label": "性能均衡", "val": int(max(15, min(98, balance_score)))},
            {"label": "主板供电", "val": int(max(15, min(98, vrm_score)))},
            {"label": "电源安全", "val": int(max(15, min(98, psu_score)))},
            {"label": "散热兼容", "val": int(max(15, min(98, cooling_score)))},
            {"label": "存储体质", "val": int(max(15, min(98, storage_score)))},
            {"label": "价格性价比", "val": int(max(15, min(98, price_score)))},
        ],
        "alerts": alerts,
        "parts": parts_output,
        "compat_checks": compat_checks,
        "optimizations": optimizations,
        "fatal_count": fatal_count,
        "f_part_count": f_part_count,
    }

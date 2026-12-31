from pathlib import Path
from typing import Any, Dict, List
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.engine.auditor import run_full_audit
from backend.engine.kb_loader import HardwareKB
from backend.engine.pk_engine import compare_reports
from backend.ingest.link_parser import parse_ecommerce_link
from backend.ingest.ocr_extractor import extract_build_from_screenshot
from backend.llm_client import BYOKLLMClient
from backend.models import (
    AuditRequest,
    ChatRequest,
    LinkParseRequest,
    OcrRequest,
    PkRequest,
    TestApiRequest,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"

app = FastAPI(title="RigAudit 整机评估助手", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

kb = HardwareKB()

DEMO_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "demo_trap",
        "title": "抖音直播间 11999 暗坑整机",
        "source_label": "抖音直播间",
        "scenario": "gaming2k",
        "quoted_price": 11999,
        "raw_text": (
            "CPU：Intel i7-14700KF 散片\n"
            "主板：二线 H610M-K D4 无马甲丐板\n"
            "显卡：RTX 4070 Ti SUPER 16G 双风扇短卡\n"
            "内存：杂牌 32G(16G×2) DDR4 3200\n"
            "固态：白牌 2TB NVMe QLC无缓\n"
            "电源：杂牌 额定750W 铜牌 双管正激非ATX3.0\n"
            "散热：四热管单塔风冷\n"
            "机箱：全封闭前板闷罐侧透ATX机箱"
        ),
    },
    {
        "id": "demo_sweetspot",
        "title": "京东 2K 高刷均衡甜品整机",
        "source_label": "京东自营",
        "scenario": "gaming2k",
        "quoted_price": 12750,
        "raw_text": (
            "CPU：AMD R7 7800X3D 散片\n"
            "主板：微星 MAG B650M MORTAR WIFI 迫击炮\n"
            "显卡：七彩虹 RTX 5070 Ti 战斧豪华版 16G 三风扇\n"
            "内存：宏碁掠夺者 32G(16G×2) DDR5 6000 C30\n"
            "固态：致态 TiPlus7100 2TB TLC\n"
            "电源：海韵 FOCUS GX-850 ATX3.1 金牌全模组\n"
            "散热：利民 PA120 SE 双塔六热管风冷\n"
            "机箱：联力 鬼斧 216 网孔高风道机箱"
        ),
    },
    {
        "id": "demo_budget",
        "title": "淘宝 8699 务实 2K 性价比单",
        "source_label": "淘宝店铺",
        "scenario": "gaming2k",
        "quoted_price": 8699,
        "raw_text": (
            "CPU：AMD R5 9600X 散片\n"
            "主板：铭瑄 MS-终结者 B650M WIFI\n"
            "显卡：影驰 RTX 5070 金属大师 12G 三风扇\n"
            "内存：金百达 32G(16G×2) DDR5 6000 C30\n"
            "固态：铠侠 SD10 2TB TLC\n"
            "电源：先马 XP750 V3 ATX3.1 金牌全模组\n"
            "散热：利民 AX120 R SE 四热管风冷\n"
            "机箱：先马 朱雀 Air 网孔机箱"
        ),
    },
]


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    return {"ok": True, "service": "RigAudit"}


@app.get("/api/presets")
async def get_presets() -> Dict[str, Any]:
    return {"presets": DEMO_PRESETS}


@app.get("/api/kb")
async def get_kb() -> Dict[str, Any]:
    return kb.get_reference_tables()


@app.post("/api/test-api")
async def test_api(req: TestApiRequest) -> Dict[str, Any]:
    client = BYOKLLMClient(req.api_config)
    ok, msg, latency_ms = await client.test_connection()
    return {"ok": ok, "message": msg, "latency_ms": latency_ms}


@app.post("/api/parse-link")
async def api_parse_link(req: LinkParseRequest) -> Dict[str, Any]:
    return await parse_ecommerce_link(req.url_or_text, req.api_config)


@app.post("/api/ocr")
async def api_ocr(req: OcrRequest) -> Dict[str, Any]:
    return await extract_build_from_screenshot(req.image_base64, req.filename, req.api_config)


@app.post("/api/audit")
async def api_audit(req: AuditRequest) -> Dict[str, Any]:
    return await run_full_audit(req, kb)


@app.post("/api/pk")
async def api_pk(req: PkRequest) -> Dict[str, Any]:
    return await compare_reports(req.reports, req.api_config)


@app.post("/api/chat")
async def api_chat(req: ChatRequest) -> Dict[str, Any]:
    r = req.report
    llm = BYOKLLMClient(req.api_config)
    if llm.enabled:
        parts_desc = "\n".join(
            f"- {p['cat']}: {p['name']} | 评级:{p['tier']}({p['tier_label']}) | 散件参考价:¥{p['price']} | 点评:{p['comment']}"
            for p in r.get("parts", [])
        )
        pa = r.get("price_audit", {})
        pw = r.get("power", {})
        ba = r.get("budget_audit") or {}
        budget_ctx = f"用户心理预算：¥{ba.get('user_budget')}（{ba.get('badge')}）\n" if ba else ""
        sys_prompt = (
            "你是 RigAudit 极度客观、严苛犀利的电脑整机评估专家。请完全围绕以下当前配置单的客观评估数据回答用户追问，"
            "绝不和稀泥、不给缩水件和高溢价找借口，给出具体型号与预算差价建议，绝不编造不存在的配件参数。\n\n"
            f"当前方案：{r.get('title')}（严苛综合分 {r.get('score')}/100，目标场景：{r.get('scenario_label')}）\n"
            f"整机标价：¥{pa.get('quoted_price')}，8大件单买参考：¥{pa.get('diy_total')}，差价：{pa.get('raw_diff')}元\n"
            f"{budget_ctx}"
            f"功耗：满载 {pw.get('load_watts')}W / 尖峰 {pw.get('peak_watts')}W / 电源 {pw.get('psu_watts')}W\n"
            f"配件明细：\n{parts_desc}"
        )
        msgs = req.history[-8:] + [{"role": "user", "content": req.question}]
        reply = await llm.chat_text(sys_prompt, msgs, temperature=0.4, max_tokens=800)
        if reply:
            return {"ok": True, "reply": reply, "mode": "ai"}

    # Clean deterministic fallback when user hasn't entered an API key yet
    q = req.question
    pa = r.get("price_audit", {})
    parts = {p["cat"]: p for p in r.get("parts", [])}
    if any(k in q for k in ["省", "差价", "散件", "溢价", "贵"]):
        diff = pa.get("raw_diff", 0)
        net = pa.get("net_premium", 0)
        reply = (
            f"当前整机标价 ¥{pa.get('quoted_price', 0):,}，8 大件单独购买参考合计 ¥{pa.get('diy_total', 0):,}。\n"
            + (
                f"即使加上 ¥{pa.get('assembly_fee_baseline', 250)} 装机费，自购散件仍能省下约 ¥{net:,}，非常建议自己买散件或换一家更透明的店铺。"
                if net > 350
                else f"差价仅 ¥{diff:,}，基本等于合理装机人工与整机质保费用，直接买整机省心又划算。"
            )
        )
    elif any(k in q for k in ["丐", "主板", "电源", "缩水"]):
        mb = parts.get("主板", {})
        psu = parts.get("电源", {})
        ssd = parts.get("固态硬盘", {})
        reply = (
            f"• 主板（{mb.get('name')}）：{mb.get('tier')}级 · {mb.get('tier_label')} — {mb.get('comment')}\n"
            f"• 电源（{psu.get('name')}）：{psu.get('tier')}级 · {psu.get('tier_label')} — {psu.get('comment')}\n"
            f"• 固态（{ssd.get('name')}）：{ssd.get('tier')}级 · {ssd.get('tier_label')} — {ssd.get('comment')}\n"
            "💡 避坑底线：显卡可以选大厂三风扇性价比款，但电源和带中高端 CPU 的主板绝对不要省。"
        )
    elif any(k in q for k in ["大模型", "ai", "32b", "显存"]):
        gpu = parts.get("显卡", {})
        reply = (
            f"当前显卡为「{gpu.get('name')}」。如果显存 ≥24GB，可全速运行 32B Q4 本地模型；"
            "16GB 显存可流畅跑 14B Q4/Q8 模型；12GB 及以下更推荐跑 7B~8B 模型。"
        )
    else:
        opt = (r.get("optimizations") or [{}])[0]
        reply = (
            f"针对「{r.get('scenario_label', '当前场景')}」，当前最优先关注：{opt.get('part', '整体均衡性')} — {opt.get('reason', '')}\n\n"
            "（提示：点击右上角「设置 API 密钥」填入你自己的 AI 密钥后，可开启自由改配与深度多轮问答。）"
        )
    return {"ok": True, "reply": reply, "mode": "rule"}


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")

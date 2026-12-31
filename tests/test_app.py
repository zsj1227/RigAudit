from fastapi.testclient import TestClient
from backend.main import app, DEMO_PRESETS

client = TestClient(app)


def test_frontend_served_and_clean():
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.text
    assert "RigAudit" in html
    assert "自定义使用场景" in html
    # Ensure engineering jargon is hidden from end-user HTML
    for forbidden in ["SQLite", "JSON", "BYOK", "FastAPI", "零幻觉", "Tool Calling", "localStorage"]:
        assert forbidden not in html, f"Found forbidden jargon in HTML: {forbidden}"


def test_health_presets_and_kb():
    assert client.get("/api/health").json()["ok"] is True
    presets = client.get("/api/presets").json()["presets"]
    assert len(presets) == 3
    kb = client.get("/api/kb").json()
    assert len(kb["mobo"]) >= 8
    assert len(kb["psu"]) >= 5
    assert len(kb["ssd"]) >= 4


def test_audit_trap_build_catches_gaiban_and_premium():
    trap = DEMO_PRESETS[0]
    resp = client.post("/api/audit", json={
        "title": trap["title"],
        "source_label": trap["source_label"],
        "raw_text": trap["raw_text"],
        "quoted_price": trap["quoted_price"],
        "scenario": "gaming2k",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["score"] < 55
    assert data["fatal_count"] >= 3
    assert data["f_part_count"] >= 3
    assert data["price_audit"]["raw_diff"] > 1000
    assert data["price_audit"]["net_premium"] > 800
    parts_by_cat = {p["cat"]: p for p in data["parts"]}
    assert parts_by_cat["主板"]["tier"] == "F"
    assert parts_by_cat["电源"]["tier"] == "F"
    assert parts_by_cat["固态硬盘"]["tier"] == "F"


def test_audit_sweetspot_build_scores_high():
    sweet = DEMO_PRESETS[1]
    resp = client.post("/api/audit", json={
        "title": sweet["title"],
        "source_label": sweet["source_label"],
        "raw_text": sweet["raw_text"],
        "quoted_price": sweet["quoted_price"],
        "scenario": "gaming2k",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["score"] >= 85
    assert data["fatal_count"] == 0
    assert data["price_audit"]["badge_type"] == "good"


def test_custom_scenario_and_ai_vram_check():
    budget = DEMO_PRESETS[2]
    resp = client.post("/api/audit", json={
        "title": budget["title"],
        "raw_text": budget["raw_text"],
        "quoted_price": budget["quoted_price"],
        "scenario": "custom",
        "custom_scenario": "本地跑 32B 大模型 + 偶尔玩黑神话 2K",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["scenario_label"] == "本地跑 32B 大模型 + 偶尔玩黑神话 2K"
    assert "32B" in data["summary"]
    assert any("显存" in a["title"] for a in data["alerts"])


def test_hard_incompatibility_detection():
    resp = client.post("/api/audit", json={
        "title": "不兼容测试单",
        "slots": {
            "cpu": "AMD R7 7800X3D",
            "motherboard": "微星 MAG B760M 迫击炮 II",
            "gpu": "RTX 5070 Ti",
            "ram": "杂牌 32G DDR4 3200",
            "ssd": "致态 TiPlus7100 2TB",
            "psu": "海韵 FOCUS GX-850 ATX3.1",
            "cooler": "利民 PA120 SE",
            "case": "联力 鬼斧 216",
        },
        "quoted_price": 11000,
        "scenario": "gaming2k",
    })
    assert resp.status_code == 200
    data = resp.json()
    alert_titles = " ".join(a["title"] for a in data["alerts"])
    assert "不匹配" in alert_titles
    assert "无法插入" in alert_titles


def test_ecommerce_link_parser_all_platforms():
    r_jd = client.post("/api/parse-link", json={
        "url_or_text": "https://item.jd.com/1000999.html 【京东自营】AMD 7800X3D + 微星B650M迫击炮 + RTX5070Ti + 海韵850W + 致态7100 2TB 标价11850"
    }).json()
    assert r_jd["platform"] == "京东"
    assert r_jd["filled_count"] >= 5
    assert r_jd["quoted_price"] == 11850

    r_tb = client.post("/api/parse-link", json={
        "url_or_text": "【淘宝】https://e.tb.cn/h.xxxx 「电竞主机 R5 9600X + RTX 5070 售价8699」"
    }).json()
    assert r_tb["platform"] == "淘宝/天猫"
    assert r_tb["filled_count"] >= 2

    r_dy = client.post("/api/parse-link", json={
        "url_or_text": "复制打开抖音 https://v.douyin.com/xxxx i7-14700KF + H610M丐板 + RTX4070TiS + 杂牌750W 标价11999"
    }).json()
    assert r_dy["platform"] == "抖音电商"
    assert r_dy["filled_count"] >= 4


def test_pk_and_chat_and_ocr_without_key():
    reports = []
    for p in DEMO_PRESETS:
        r = client.post("/api/audit", json={
            "title": p["title"],
            "source_label": p["source_label"],
            "raw_text": p["raw_text"],
            "quoted_price": p["quoted_price"],
            "scenario": "gaming2k",
        }).json()
        reports.append(r)

    pk = client.post("/api/pk", json={"reports": reports}).json()
    assert pk["winner_id"] == reports[1]["id"]
    assert "淘汰" in pk["verdict"]

    chat = client.post("/api/chat", json={
        "question": "自购散件能省多少钱？",
        "report": reports[0],
        "history": [],
    }).json()
    assert chat["ok"] is True
    assert "省" in chat["reply"]

    ocr = client.post("/api/ocr", json={
        "image_base64": "data:image/png;base64,iVBORw0KGgo=",
        "filename": "test.png",
    }).json()
    assert ocr["ok"] is False
    assert "API" in ocr["error"] or "密钥" in ocr["error"]


def test_strict_scoring_and_optional_user_budget():
    # 1. Aesthetic bloat + 8GB GPU + non-ATX3 PSU on 2K build should be strictly penalized
    bloat = client.post("/api/audit", json={
        "title": "面子工程海景房测试单",
        "quoted_price": 6899,
        "scenario": "gaming2k",
        "raw_text": (
            "CPU：AMD R5 7500F\n主板：铭瑄 MS-终结者 B650M WIFI\n"
            "显卡：RTX 4060 Ti 8G\n内存：金百达 32G DDR5 6000 C30\n"
            "固态：铠侠 SD10 1TB TLC\n电源：长城 650W 铜牌直出\n"
            "散热：瓦尔基里 GL360 360一体式水冷\n机箱：常规海景房双面玻璃机箱"
        ),
    }).json()
    assert bloat["budget_audit"] is None
    assert bloat["score"] < 76
    alert_text = " ".join(a["title"] for a in bloat["alerts"])
    assert "360" in alert_text or "8GB" in alert_text or "ATX 3" in alert_text

    # 2. Over-budget audit should trigger danger status and lower score
    sweet = DEMO_PRESETS[1]
    over_b = client.post("/api/audit", json={
        "title": sweet["title"],
        "raw_text": sweet["raw_text"],
        "quoted_price": sweet["quoted_price"],
        "user_budget": 9000,
        "scenario": "gaming2k",
    }).json()
    assert over_b["budget_audit"]["status"] == "danger"
    assert over_b["budget_audit"]["diff_from_budget"] > 3000

    # 3. Within budget but weak GPU efficiency (10K budget with 4060 8G)
    low_eff = client.post("/api/audit", json={
        "title": "高预算低显卡测试",
        "raw_text": (
            "CPU：AMD R5 7500F\n主板：华硕 TUF B650M 重炮手\n"
            "显卡：NVIDIA RTX 4060 8G\n内存：金百达 32G DDR5 6000 C30\n"
            "固态：致态 TiPlus7100 2TB\n电源：海韵 FOCUS GX-850 ATX3.1\n"
            "散热：利民 PA120 SE\n机箱：联力 鬼斧 216"
        ),
        "quoted_price": 8500,
        "user_budget": 10000,
        "scenario": "gaming2k",
    }).json()
    assert low_eff["budget_audit"]["status"] == "warn"
    assert "显卡档位" in low_eff["budget_audit"]["badge"]


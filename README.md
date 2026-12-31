# RigAudit · 智能电脑整机评估与避坑助手

<p align="center">
  <strong>用专业拆解标准一眼看穿整机暗坑：主板供电丐版 · 杂牌高危电源 · QLC 缩水固态 · 散件差价与预算审计</strong>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-Web%20App-009688?logo=fastapi&logoColor=white" />
  <img alt="BYOK" src="https://img.shields.io/badge/AI%20Key-自带%20API%20开箱即用-2563EB" />
  <img alt="Tests" src="https://img.shields.io/badge/Tests-9%20Passed-059669" />
</p>

---

## 📸 界面预览

### 1. 整机评估工作台（严苛打分 · 散件差价 · 心理预算审计）
支持粘贴 **淘宝 / 京东 / 抖音链接**、**拍照 / `Ctrl+V` 截图识单**、**自由粘贴配置单** 或 **8 大件微调**；可选填**心理预算**与**自定义使用场景**，实时输出六维雷达图、整机 vs 散件单买差价审计以及关键避坑结论。

![RigAudit 整机评估工作台](docs/screenshots/workbench.png)

### 2. 8 大配件逐件底层拆解 + 物理兼容与去丐整改
点击任意配件展开底层硬指标（主板供电相数/DrMOS/持续带载上限、电源安全评级与拓扑架构、固态颗粒与独立缓存），自动校验接口/限长/限高与瞬时尖峰功耗，并给出可直接落地的去丐平替方案。

![RigAudit 8大件逐件拆解与兼容校验](docs/screenshots/parts-audit.png)

### 3. 多方案横向 PK 对比台
支持将 **2~4 套整机方案**加入横向对比，同屏叠加六维能力雷达图，自动高亮每项优胜用料与避坑雷件，并给出清晰直接的最终选买裁决。

![RigAudit 多方案横向 PK 对比台](docs/screenshots/pk-compare.png)

---

## ✨ 核心特性

- **极度客观、严苛的硬件评分体系**
  - 绝不“和稀泥”给虚高分：严查小马拉大车（无马甲丐板带高功耗 CPU）、杂牌双管正激/非 ATX 3.x 电源、QLC 无缓/混料抽奖固态、闷罐机箱、以及“给低功耗 U 配 360 水冷海景房却砍显卡预算”的面子工程。
  - 模糊型号零容忍：只要主板、电源、固态、显卡未写明具体品牌与系列型号，立即标红提示风险。
- **整机报价 vs 单独购买散件差价审计**
  - 自动汇总 8 大件散件市场参考价，对比商家整机标价，计算绝对差价、溢价率与扣除合理装机人工费后的净差额，自动预警“高溢价宰客单”与“远低于散件底价的翻新/矿卡风险单”。
- **心理预算（选填）与花钱效率评估**
  - 点击「🎯 填写心理预算（选填）」可输入任意预算或一键选档，系统会将**是否超预算**及**同预算下显卡档位是否偏低（花钱效率）**纳入性价比综合打分。
- **自定义使用场景**
  - 内置 2K/4K 游戏、本地 AI 大模型、剪辑渲染、静音办公，并支持自由输入任意具体场景需求（例如“黑神话悟空 2K 高画质 + 偶尔 PR 剪辑 4K + 静音”）。
- **多渠道快捷导入**
  - **电商链接识别**：支持粘贴淘宝/天猫、京东、抖音商品链接或分享口令提取配置（若遇平台登录访问限制，自动提取已有信息并提示一键转截图补全）。
  - **拍照 / 截图识单**：支持点击上传、拖拽图片以及全局 `Ctrl+V` 直接粘贴剪贴板截图，由多模态视觉模型自动提取 8 大件与标价。
- **开箱即用，自带 API 密钥**
  - 无需修改任何代码！启动后点击网页右上角「设置 API 密钥」，填入自己的 **DeepSeek / OpenAI / Google Gemini / 通义千问 / OpenRouter** 或本地 Ollama 等任意兼容接口密钥即可启用（密钥仅保存在当前浏览器本地）。
  - 即使暂不填写密钥，核心的本地鉴丐规则、兼容性体检、散件差价核算与多方案 PK 同样可离线完整运行。

---

## 🚀 快速启动

### Windows（推荐）
直接双击项目根目录的 `start.bat`，脚本会自动创建虚拟环境、安装依赖并打开浏览器访问 `http://127.0.0.1:8000`。

### macOS / Linux
```bash
chmod +x start.sh
./start.sh
```

### 手动启动
```bash
git clone https://github.com/zsj1227/RigAudit.git
cd RigAudit

python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

打开浏览器访问：`http://127.0.0.1:8000`

---

## 🧪 运行自动化测试

```bash
pytest -v tests/test_app.py
```

---

## 📁 目录结构

```text
RigAudit/
├── backend/
│   ├── main.py                  # FastAPI 服务入口与 API 路由
│   ├── models.py                # 请求/响应模型定义
│   ├── llm_client.py            # 自带 API 密钥统一适配层（文本 + 视觉识图）
│   ├── engine/
│   │   ├── kb_loader.py         # 硬件参考库加载与中文别名匹配
│   │   ├── parser.py            # 配置单解析器
│   │   ├── auditor.py           # 严苛鉴丐评分、兼容校验、散件差价与预算审计引擎
│   │   └── pk_engine.py         # 多方案横向 PK 对比裁决引擎
│   ├── ingest/
│   │   ├── link_parser.py       # 淘宝 / 京东 / 抖音链接与口令解析
│   │   └── ocr_extractor.py     # 截图/拍照多模态识单
│   └── data/
│       └── hardware_kb.json     # 硬件供电/电源分级/固态颗粒与散件参考行情库
├── frontend/                    # Web 前端界面（支持浅色/深色主题）
├── docs/screenshots/            # README 预览截图
├── tests/                       # 自动化回归测试
├── start.bat / start.sh         # 一键启动脚本
└── requirements.txt
```

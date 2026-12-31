const STORAGE_API_KEY = 'rigaudit_api_cfg_v1';
const STORAGE_PK_KEY = 'rigaudit_pk_reports_v1';
const PK_COLORS = ['#dc2626', '#059669', '#2563eb', '#7c3aed'];

const PROVIDER_DEFAULTS = {
  deepseek: { url: 'https://api.deepseek.com/v1', text: 'deepseek-chat', vision: 'qwen-vl-max' },
  openai: { url: 'https://api.openai.com/v1', text: 'gpt-4o', vision: 'gpt-4o-mini' },
  gemini: { url: 'https://generativelanguage.googleapis.com/v1beta/openai', text: 'gemini-2.5-pro', vision: 'gemini-2.5-flash' },
  qwen: { url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', text: 'qwen-plus', vision: 'qwen-vl-max' },
  openrouter: { url: 'https://openrouter.ai/api/v1', text: 'anthropic/claude-3.7-sonnet', vision: 'google/gemini-2.5-flash' },
  custom: { url: 'http://localhost:11434/v1', text: 'qwen2.5:32b', vision: 'qwen2.5vl:7b' }
};

const SAMPLE_LINKS = {
  douyin: '8.21 复制打开抖音，看看【某电竞整机直播间】i7-14700KF + H610M-K D4无马甲丐板 + RTX 4070 Ti SUPER 双风扇短卡 + 杂牌32G DDR4 3200 + 白牌2TB QLC无缓 + 杂牌750W铜牌双管正激 + 四热管单塔 + 闷罐机箱 整机价11999 https://v.douyin.com/example/',
  jd: 'https://item.jd.com/100092847122.html 【京东自营】AMD 7800X3D + 微星B650M迫击炮WIFI + 七彩虹RTX5070Ti战斧三风扇 + 宏碁掠夺者32G DDR5 6000 C30 + 致态TiPlus7100 2TB + 海韵FOCUS GX-850 ATX3.1 + 利民PA120 SE + 联力鬼斧216 标价12750',
  taobao: '【淘宝】https://e.tb.cn/h.example 「电竞主机 R5 9600X + 铭瑄B650M终结者 + RTX 5070金属大师 整机8699」点击链接直接打开'
};

const SLOT_META = [
  ['cpu', 'CPU'],
  ['motherboard', '主板'],
  ['gpu', '显卡'],
  ['ram', '内存'],
  ['ssd', '固态'],
  ['psu', '电源'],
  ['cooler', '散热'],
  ['case', '机箱']
];

let presets = [];
let activePresetId = null;
let currentMode = 'link';
let currentSourceLabel = '手动输入';
let currentReport = null;
let chatHistory = [];
let pkReports = [];
let kbCache = null;
let budgetEnabled = false;

let apiConfig = {
  provider: 'deepseek',
  base_url: PROVIDER_DEFAULTS.deepseek.url,
  api_key: '',
  text_model: PROVIDER_DEFAULTS.deepseek.text,
  vision_model: PROVIDER_DEFAULTS.deepseek.vision
};

function showToast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => t.classList.remove('show'), 2800);
}

function escapeHtml(str) {
  return String(str ?? '').replace(/[&<>"']/g, s => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[s]));
}

function getActiveApiConfig() {
  return apiConfig.api_key && apiConfig.api_key.trim() ? apiConfig : null;
}

function getCurrentScenarioLabel() {
  const sel = document.getElementById('scenarioSelect');
  if (sel.value === 'custom') {
    return document.getElementById('customScenarioInput').value.trim() || '自定义使用场景';
  }
  return sel.selectedOptions[0].text;
}

// ==================== API CONFIG ====================
function loadSavedApiConfig() {
  try {
    const raw = localStorage.getItem(STORAGE_API_KEY);
    if (raw) {
      apiConfig = { ...apiConfig, ...JSON.parse(raw) };
    }
  } catch {}
  syncApiModalUI();
  updateApiStatusBadge();
}

function syncApiModalUI() {
  document.querySelectorAll('.prov-btn').forEach(b => {
    b.classList.toggle('active', b.dataset.prov === apiConfig.provider);
  });
  document.getElementById('apiBaseUrl').value = apiConfig.base_url || '';
  document.getElementById('apiKeyInput').value = apiConfig.api_key || '';
  document.getElementById('textModelInput').value = apiConfig.text_model || '';
  document.getElementById('visionModelInput').value = apiConfig.vision_model || '';
}

function updateApiStatusBadge() {
  const dot = document.getElementById('apiStatusDot');
  const label = document.getElementById('apiStatusLabel');
  if (apiConfig.api_key && apiConfig.api_key.trim()) {
    dot.classList.add('connected');
    label.textContent = `${apiConfig.provider.toUpperCase()} 已连接`;
  } else {
    dot.classList.remove('connected');
    label.textContent = '设置 API 密钥';
  }
}

// ==================== PIPELINE ====================
function renderPipeline(stage = 4) {
  const scenarioShort = getCurrentScenarioLabel().slice(0, 14);
  const steps = [
    { title: '1. 提取整机 8 大件与报价', meta: '识别全部核心配件型号与商家标价' },
    { title: '2. 核查主板供电与电源/固态用料', meta: '比对供电规格、电源安全等级与固态颗粒' },
    { title: '3. 核算整机与散件单买差价', meta: '汇总市场参考价与合理装机费用基线' },
    { title: '4. 兼容性体检与改配方案生成', meta: `结合「${scenarioShort}」需求生成评估报告` }
  ];
  document.getElementById('pipelineSteps').innerHTML = steps.map((s, i) => {
    const st = i < stage ? 'done' : (i === stage ? 'running' : '');
    return `
      <div class="pipe-step ${st}">
        <div class="pipe-dot">${st === 'done' ? '✓' : (st === 'running' ? '…' : i + 1)}</div>
        <div><div class="pipe-title">${s.title}</div><div class="pipe-meta">${s.meta}</div></div>
      </div>
    `;
  }).join('');
  const stEl = document.getElementById('traceStatus');
  stEl.textContent = stage < 4 ? `检测中 (${stage + 1}/4)...` : '全部完成';
  stEl.style.color = stage < 4 ? 'var(--primary)' : 'var(--good)';
}

// ==================== SLOTS UI ====================
function renderSlotInputs(slotsObj = {}) {
  document.getElementById('slotInputs').innerHTML = SLOT_META.map(([k, lbl]) => `
    <div class="slot-item">
      <span class="slot-tag">${lbl}</span>
      <input class="form-control" data-slot-key="${k}" value="${escapeHtml(slotsObj[k] || '')}" placeholder="输入${lbl}型号" />
    </div>
  `).join('');
}

function readSlotInputs() {
  const res = {};
  document.querySelectorAll('[data-slot-key]').forEach(inp => {
    res[inp.dataset.slotKey] = inp.value.trim();
  });
  return res;
}

// ==================== CHARTS ====================
function renderScoreRing(score, type) {
  const map = { good: '#059669', info: '#0284c7', warn: '#d97706', danger: '#dc2626' };
  const stroke = map[type] || '#2563eb';
  const r = 53, circ = 2 * Math.PI * r;
  document.getElementById('scoreRingSvg').innerHTML = `
    <circle cx="67" cy="67" r="${r}" fill="none" stroke="var(--border)" stroke-width="11"/>
    <circle cx="67" cy="67" r="${r}" fill="none" stroke="${stroke}" stroke-width="11"
      stroke-linecap="round" stroke-dasharray="${circ}" stroke-dashoffset="${circ * (1 - score / 100)}"
      transform="rotate(-90 67 67)"/>
    <text x="67" y="63" text-anchor="middle" fill="var(--text)" font-size="33" font-weight="800" font-family="var(--mono)">${score}</text>
    <text x="67" y="83" text-anchor="middle" fill="var(--text-muted)" font-size="11.5" font-weight="600">整机综合分</text>
  `;
}

function drawRadarSvg(svgId, seriesList, width, height, maxR) {
  if (!seriesList.length) return;
  const cx = width / 2, cy = height / 2 + 2;
  const dims = seriesList[0].dims;
  const n = dims.length;
  const angle = i => (Math.PI * 2 * i) / n - Math.PI / 2;
  const pt = (i, ratio) => [cx + Math.cos(angle(i)) * maxR * ratio, cy + Math.sin(angle(i)) * maxR * ratio];

  let html = '';
  [0.25, 0.5, 0.75, 1].forEach(lv => {
    html += `<polygon points="${dims.map((_, i) => pt(i, lv).join(',')).join(' ')}" fill="none" stroke="var(--border)" stroke-width="1"/>`;
  });
  dims.forEach((d, i) => {
    const [x2, y2] = pt(i, 1);
    html += `<line x1="${cx}" y1="${cy}" x2="${x2}" y2="${y2}" stroke="var(--border)" stroke-width="1"/>`;
    const [lx, ly] = pt(i, 1.25);
    html += `<text x="${lx}" y="${ly + 3}" text-anchor="middle" fill="var(--text-secondary)" font-size="10.5" font-weight="600">${d.label}</text>`;
  });

  seriesList.forEach(s => {
    const pts = s.dims.map((d, i) => pt(i, d.val / 100).join(',')).join(' ');
    html += `<polygon points="${pts}" fill="${s.color}" fill-opacity="0.14" stroke="${s.color}" stroke-width="2"/>`;
    s.dims.forEach((d, i) => {
      const [x, y] = pt(i, d.val / 100);
      html += `<circle cx="${x}" cy="${y}" r="3" fill="${s.color}"/>`;
    });
  });
  document.getElementById(svgId).innerHTML = html;
}

// ==================== AUDIT API CALL & RENDER ====================
async function runAudit(overridePayload = null) {
  const btn = document.getElementById('runAuditBtn');
  btn.disabled = true;
  renderPipeline(1);

  const scenario = document.getElementById('scenarioSelect').value;
  const customScenario = document.getElementById('customScenarioInput').value.trim();
  const quotedRaw = document.getElementById('quotedPriceInput').value.trim();
  const quotedPrice = quotedRaw ? Number(quotedRaw) : null;
  const budgetRaw = budgetEnabled ? document.getElementById('userBudgetInput').value.trim() : '';
  const userBudget = budgetRaw && Number(budgetRaw) > 0 ? Number(budgetRaw) : null;

  const payload = overridePayload || {
    title: document.getElementById('buildTitleInput').value.trim() || '待评估整机方案',
    source_label: currentSourceLabel,
    raw_text: document.getElementById('rawBuildText').value.trim(),
    slots: currentMode === 'slots' ? readSlotInputs() : null,
    quoted_price: quotedPrice,
    user_budget: userBudget,
    scenario,
    custom_scenario: customScenario,
    api_config: getActiveApiConfig()
  };

  try {
    renderPipeline(2);
    const resp = await fetch('/api/audit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!resp.ok) throw new Error(`评估服务异常 (${resp.status})`);
    const report = await resp.json();
    currentReport = report;
    chatHistory = [];

    document.getElementById('rawBuildText').value = report.raw_text;
    document.getElementById('quotedPriceInput').value = report.price_audit.quoted_price;
    document.getElementById('buildTitleInput').value = report.title;
    renderSlotInputs(report.slots);

    renderPipeline(4);
    renderDashboard(report);
  } catch (err) {
    showToast(`评估失败：${err.message}`);
  } finally {
    btn.disabled = false;
  }
}

function renderDashboard(r) {
  const pa = r.price_audit;
  const pw = r.power;
  const colorMap = { good: '#059669', info: '#0284c7', warn: '#d97706', danger: '#dc2626' };
  const accent = colorMap[r.verdict_type] || '#2563eb';

  document.getElementById('reportTitle').textContent = `整机评估报告 · ${r.title}`;
  document.getElementById('sourceTag').textContent = `来源：${r.source_label}`;

  renderScoreRing(r.score, r.verdict_type);
  drawRadarSvg('radarSvg', [{ dims: r.radar, color: accent }], 236, 210, 70);

  const pill = document.getElementById('verdictPill');
  pill.className = `verdict-pill pill-${r.verdict_type}`;
  pill.textContent = r.verdict;
  document.getElementById('verdictSub').textContent = r.verdict_sub;

  document.getElementById('kpiGrid').innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">整机报价 vs 散件单买</div>
      <div class="kpi-value mono">¥${pa.quoted_price.toLocaleString()}</div>
      <div class="kpi-sub" style="color:${pa.net_premium > 400 ? 'var(--danger)' : 'var(--good)'};font-weight:600">
        散件 ¥${pa.diy_total.toLocaleString()} · 差价 ${pa.raw_diff >= 0 ? '+' : ''}¥${pa.raw_diff} (${pa.premium_pct}%)
      </div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">致命硬伤 / 避坑雷件</div>
      <div class="kpi-value mono" style="color:${r.fatal_count > 0 ? 'var(--danger)' : 'var(--good)'}">${r.fatal_count} 项致命 · ${r.f_part_count} 件 F 级</div>
      <div class="kpi-sub">覆盖主板供电 / 电源 / 固态 / 散热</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">满载功耗 / 瞬时尖峰</div>
      <div class="kpi-value mono">${pw.load_watts}W / ${pw.peak_watts}W</div>
      <div class="kpi-sub">当前电源 ${pw.psu_watts}W（推荐 ≥${pw.recommended_psu_w}W）</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">目标使用场景评估</div>
      <div class="kpi-value" style="font-size:15px;line-height:1.35">${escapeHtml(r.scenario_label)}</div>
      <div class="kpi-sub" style="color:${pa.net_premium > 400 ? 'var(--danger)' : 'var(--good)'};font-weight:600">
        ${pa.net_premium > 400 ? '溢价偏高 · 建议自购散件或换店' : '整机差价合理 · 可放心入手'}
      </div>
    </div>
  `;

  document.getElementById('summaryComment').innerHTML = `<strong>专家总评（针对「${escapeHtml(r.scenario_label)}」）：</strong>${escapeHtml(r.summary)}`;

  // Price Diff Panel
  const pBadge = document.getElementById('priceDiffBadge');
  pBadge.className = `verdict-pill pill-${pa.badge_type}`;
  pBadge.textContent = pa.badge_text;

  document.getElementById('priceCompareHero').innerHTML = `
    <div class="price-stat">
      <div class="price-stat-label">商家整机标价</div>
      <div class="price-stat-num mono">¥${pa.quoted_price.toLocaleString()}</div>
      <div class="price-stat-note">${escapeHtml(r.source_label)}</div>
    </div>
    <div class="price-stat">
      <div class="price-stat-label">8 大件单独购买合计</div>
      <div class="price-stat-num mono" style="color:var(--primary)">¥${pa.diy_total.toLocaleString()}</div>
      <div class="price-stat-note">按当前主流电商与散片参考行情</div>
    </div>
    <div class="price-stat">
      <div class="price-stat-label">整机与散件绝对差价</div>
      <div class="price-stat-num mono" style="color:${pa.raw_diff > 500 ? 'var(--danger)' : 'var(--good)'}">${pa.raw_diff >= 0 ? '+' : ''}¥${pa.raw_diff.toLocaleString()}</div>
      <div class="price-stat-note">差价比例 ${pa.premium_pct}%</div>
    </div>
    <div class="price-stat">
      <div class="price-stat-label">扣除 ¥${pa.assembly_fee_baseline} 装机费后净差额</div>
      <div class="price-stat-num mono" style="color:${pa.net_premium > 400 ? 'var(--danger)' : 'var(--good)'}">${pa.net_premium > 0 ? `+¥${pa.net_premium.toLocaleString()}` : `省 ¥${Math.abs(pa.net_premium).toLocaleString()}`}</div>
      <div class="price-stat-note">${pa.net_premium > 400 ? '商家溢价偏高' : '含人工与整机质保划算'}</div>
    </div>
  `;

  const maxVal = Math.max(pa.quoted_price, pa.diy_total + pa.assembly_fee_baseline, 1);
  document.getElementById('priceBarCompare').innerHTML = `
    <div class="pbar-row">
      <span style="font-weight:700">商家整机报价</span>
      <div class="pbar-track"><div class="pbar-fill" style="width:${(pa.quoted_price / maxVal * 100).toFixed(1)}%;background:${pa.net_premium > 400 ? 'var(--danger)' : 'var(--primary)'}"></div></div>
      <span class="mono" style="text-align:right;font-weight:700">¥${pa.quoted_price.toLocaleString()}</span>
    </div>
    <div class="pbar-row">
      <span style="font-weight:700">自购散件 + 装机费</span>
      <div class="pbar-track"><div class="pbar-fill" style="width:${((pa.diy_total + pa.assembly_fee_baseline) / maxVal * 100).toFixed(1)}%;background:var(--good)"></div></div>
      <span class="mono" style="text-align:right;font-weight:700">¥${(pa.diy_total + pa.assembly_fee_baseline).toLocaleString()}</span>
    </div>
  `;
  document.getElementById('priceVerdictExplain').innerHTML = `📊 <strong>价差审计结论：</strong>${escapeHtml(pa.explain)}`;

  const budgetBox = document.getElementById('budgetAuditBox');
  if (r.budget_audit) {
    const ba = r.budget_audit;
    budgetBox.style.display = 'block';
    budgetBox.className = `budget-audit-box ${ba.status}`;
    budgetBox.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px;">
        <strong>🎯 心理预算性价比审计（你的预算 ¥${ba.user_budget.toLocaleString()}）</strong>
        <span class="verdict-pill pill-${ba.status}" style="margin:0;font-size:11px;padding:2px 8px">${escapeHtml(ba.badge)}</span>
      </div>
      <div style="color:var(--text-secondary)">${escapeHtml(ba.explain)}</div>
    `;
  } else {
    budgetBox.style.display = 'none';
  }

  // Alerts
  document.getElementById('alertCountText').textContent = `共 ${r.alerts.length} 条发现`;
  document.getElementById('alertsList').innerHTML = r.alerts.map(a => `
    <div class="alert-item ${a.level}">
      <span class="alert-badge">${escapeHtml(a.tag)}</span>
      <div>
        <div class="alert-title">${escapeHtml(a.title)}</div>
        <div class="alert-desc">${escapeHtml(a.desc)}</div>
        <span class="alert-source">${escapeHtml(a.source)}</span>
      </div>
    </div>
  `).join('');

  // Parts Table
  const tbody = document.getElementById('partsTableBody');
  tbody.innerHTML = r.parts.map((p, i) => `
    <tr class="part-row" data-idx="${i}">
      <td style="font-size:11.5px;font-weight:700;color:var(--text-muted)">${escapeHtml(p.cat)}</td>
      <td>
        <div style="font-weight:700">${escapeHtml(p.name)}</div>
        <div class="mono" style="font-size:11.5px;color:var(--text-muted)">单买参考 ¥${p.price.toLocaleString()}</div>
      </td>
      <td><span class="tier-badge tier-${p.tier}">${p.tier} · ${escapeHtml(p.tier_label)}</span></td>
      <td><div class="spec-chips">${p.chips.map(c => `<span class="spec-chip ${c.bad ? 'bad' : (c.ok ? 'ok' : '')}">${escapeHtml(c.t)}</span>`).join('')}</div></td>
      <td style="font-size:12.5px;color:var(--text-secondary)">${escapeHtml(p.comment)}</td>
    </tr>
    <tr class="part-detail-row ${i === 1 || i === 5 ? 'open' : ''}" id="part-detail-${i}">
      <td colspan="5">
        <div class="detail-box">
          <div>
            <div style="font-weight:700;margin-bottom:6px">🔬 底层拆解参数</div>
            <div class="detail-kv">${Object.entries(p.details || {}).map(([k, v]) => `<div class="detail-k">${escapeHtml(k)}</div><div>${escapeHtml(v)}</div>`).join('')}</div>
          </div>
          <div style="border-left:1px solid var(--border);padding-left:14px;">
            <div style="font-weight:700;margin-bottom:6px;color:var(--primary)">💡 专家建议</div>
            <div style="color:var(--text-secondary)">${escapeHtml(p.advice)}</div>
          </div>
        </div>
      </td>
    </tr>
  `).join('');
  tbody.querySelectorAll('.part-row').forEach(row => row.addEventListener('click', () => {
    document.getElementById(`part-detail-${row.dataset.idx}`).classList.toggle('open');
  }));

  // Compat & Power
  document.getElementById('powerRatioText').textContent = `满载 ${pw.load_ratio}% · 尖峰 ${pw.peak_watts}W / ${pw.psu_watts}W`;
  const fill = document.getElementById('powerBarFill');
  fill.style.width = `${pw.load_ratio}%`;
  fill.style.background = pw.peak_overflow || pw.load_ratio > 80 ? 'var(--danger)' : 'var(--good)';
  document.getElementById('powerDetailText').innerHTML = `<span>满载 ${pw.load_watts}W</span><span>${pw.peak_overflow ? '⚠️ 尖峰功耗超过电源额定值' : '✅ 功耗余量处于安全高效区间'}</span>`;

  const failCnt = r.compat_checks.filter(c => c.status === 'danger').length;
  document.getElementById('compatSummary').textContent = failCnt > 0 ? `${failCnt} 项阻断不兼容` : '全部通过';
  document.getElementById('compatSummary').style.color = failCnt > 0 ? 'var(--danger)' : 'var(--good)';
  document.getElementById('compatList').innerHTML = r.compat_checks.map(c => `
    <div class="check-row">
      <span style="font-weight:600">${escapeHtml(c.name)}</span>
      <span class="verdict-pill ${c.status === 'ok' ? 'pill-good' : (c.status === 'warn' ? 'pill-warn' : 'pill-danger')}" style="margin:0;padding:2px 8px;font-size:11px">${escapeHtml(c.text)}</span>
    </div>
  `).join('');

  // Optimizations
  document.getElementById('optScoreGain').textContent = r.fatal_count > 0 ? '建议优先按以下顺序替换' : '配置已很稳健';
  document.getElementById('optDiffList').innerHTML = r.optimizations.map(o => `
    <div class="diff-item">
      <div style="display:flex;justify-content:space-between;font-weight:700">
        <span>${escapeHtml(o.part)}</span><span class="mono" style="color:var(--primary)">${escapeHtml(o.delta)}</span>
      </div>
      <div class="diff-change"><span class="diff-old">${escapeHtml(o.old)}</span> → <span class="diff-new">${escapeHtml(o.next)}</span></div>
      <div style="color:var(--text-secondary);font-size:12px">${escapeHtml(o.reason)}</div>
    </div>
  `).join('');

  renderChatIntro(r);
}

// ==================== MULTI-BUILD PK ====================
function savePkList() {
  try { localStorage.setItem(STORAGE_PK_KEY, JSON.stringify(pkReports)); } catch {}
  document.getElementById('pkCountBadge').textContent = pkReports.length;
}

function addReportToPk(report) {
  if (!report) return;
  const existsIdx = pkReports.findIndex(x => x.title === report.title && x.price_audit.quoted_price === report.price_audit.quoted_price);
  if (existsIdx >= 0) {
    pkReports[existsIdx] = report;
  } else {
    if (pkReports.length >= 4) pkReports.shift();
    pkReports.push(report);
  }
  savePkList();
}

window.removeFromPk = function(idx) {
  pkReports.splice(idx, 1);
  savePkList();
  renderPKView();
};

window.inspectPkReport = function(idx) {
  const r = pkReports[idx];
  if (!r) return;
  currentReport = r;
  document.getElementById('rawBuildText').value = r.raw_text;
  document.getElementById('buildTitleInput').value = r.title;
  document.getElementById('quotedPriceInput').value = r.price_audit.quoted_price;
  renderSlotInputs(r.slots);
  renderDashboard(r);
  switchMainView('workbench');
};

async function renderPKView() {
  document.getElementById('pkCountBadge').textContent = pkReports.length;
  if (pkReports.length < 2) {
    document.getElementById('pkSummaryCards').innerHTML = `<div style="padding:20px;color:var(--text-muted)">请至少在工作台评估并加入 2 套方案，即可开始横向 PK 对比。</div>`;
    document.getElementById('pkVerdictBox').textContent = '等待加入至少 2 套整机方案...';
    document.getElementById('pkMatrixTable').innerHTML = '';
    document.getElementById('pkRadarSvg').innerHTML = '';
    document.getElementById('pkRadarLegend').innerHTML = '';
    return;
  }

  const colored = pkReports.map((r, i) => ({ ...r, _color: PK_COLORS[i % PK_COLORS.length] }));
  drawRadarSvg('pkRadarSvg', colored.map(it => ({ dims: it.radar, color: it._color })), 265, 230, 74);
  document.getElementById('pkRadarLegend').innerHTML = colored.map(it => `
    <span style="display:inline-flex;align-items:center;gap:5px;font-weight:600">
      <span style="width:10px;height:10px;border-radius:3px;background:${it._color}"></span>${escapeHtml(it.title.slice(0, 12))}
    </span>
  `).join('');

  // Call backend PK verdict API
  let pkMeta = { winner_id: colored[0].id, best_value_id: colored[0].id, verdict: '正在计算对比结论...' };
  try {
    const resp = await fetch('/api/pk', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reports: pkReports, api_config: getActiveApiConfig() })
    });
    if (resp.ok) pkMeta = await resp.json();
  } catch {}

  document.getElementById('pkSummaryCards').innerHTML = colored.map((it, idx) => {
    const pa = it.price_audit;
    const isWin = it.id === pkMeta.winner_id;
    return `
      <div class="pk-summary-card ${isWin ? 'winner' : ''}">
        <div>
          <div class="pk-color-bar" style="background:${it._color}"></div>
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
            <strong style="font-size:13.5px">${escapeHtml(it.title)}</strong>
            ${isWin ? '<span class="verdict-pill pill-good" style="margin:0;font-size:10.5px;padding:1px 7px">🏆 综合优胜</span>' : ''}
          </div>
          <div style="font-size:11.5px;color:var(--text-muted);margin-top:3px">${escapeHtml(it.source_label)} · ${escapeHtml(it.scenario_label)}</div>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:baseline;">
          <div>
            <div class="mono" style="font-size:26px;font-weight:800;color:${it._color}">${it.score}<span style="font-size:12px;color:var(--text-muted)"> /100</span></div>
            <div style="font-size:11.5px;color:var(--text-secondary)">${escapeHtml(it.verdict)}</div>
          </div>
          <div style="text-align:right">
            <div class="mono" style="font-size:16px;font-weight:800">¥${pa.quoted_price.toLocaleString()}</div>
            <div class="mono" style="font-size:11px;color:${pa.net_premium > 400 ? 'var(--danger)' : 'var(--good)'}">散件 ¥${pa.diy_total.toLocaleString()} (${pa.raw_diff >= 0 ? '+' : ''}¥${pa.raw_diff})</div>
          </div>
        </div>
        <div style="display:flex;gap:6px;">
          <button class="btn btn-sm" style="flex:1" onclick="inspectPkReport(${idx})">查看详情</button>
          <button class="btn btn-sm btn-danger-ghost" onclick="removeFromPk(${idx})">移除</button>
        </div>
      </div>
    `;
  }).join('');

  document.getElementById('pkVerdictBox').innerHTML = `<strong>⚖️ 横向 PK 终极裁决：</strong>${escapeHtml(pkMeta.verdict)}`;

  const cats = ['整机报价 / 散件差价', 'CPU', '主板 (供电拆解)', '显卡', '内存', '固态硬盘', '电源 (安全评级)', '散热器', '机箱', '功耗与安全余量'];
  const headerHtml = `<thead><tr><th style="width:140px">对比维度</th>${colored.map(it => `<th><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${it._color};margin-right:6px"></span>${escapeHtml(it.title)}</th>`).join('')}</tr></thead>`;
  const rowsHtml = cats.map((cat, idx) => {
    if (idx === 0) {
      return `<tr><td style="font-weight:700">${cat}</td>${colored.map(it => {
        const pa = it.price_audit;
        const cls = it.id === pkMeta.best_value_id ? 'pk-cell-win' : (pa.net_premium > 500 ? 'pk-cell-lose' : '');
        return `<td class="${cls}"><div class="mono" style="font-weight:800">整机 ¥${pa.quoted_price.toLocaleString()}</div><div class="mono" style="font-size:11.5px;color:var(--text-secondary)">散件 ¥${pa.diy_total.toLocaleString()} · 差价 ${pa.raw_diff >= 0 ? '+' : ''}¥${pa.raw_diff}</div></td>`;
      }).join('')}</tr>`;
    }
    if (idx === cats.length - 1) {
      return `<tr><td style="font-weight:700">${cat}</td>${colored.map(it => {
        const pw = it.power;
        return `<td class="${pw.peak_overflow ? 'pk-cell-lose' : 'pk-cell-win'}"><div class="mono" style="font-weight:700">满载 ${pw.load_watts}W / 尖峰 ${pw.peak_watts}W</div><div style="font-size:11.5px">配 ${pw.psu_watts}W · ${pw.peak_overflow ? '⚠️ 尖峰过载风险' : '✅ 余量充足'}</div></td>`;
      }).join('')}</tr>`;
    }
    const partIdx = idx - 1;
    return `<tr><td style="font-weight:700">${cat}</td>${colored.map(it => {
      const p = it.parts[partIdx];
      const cls = p.tier === 'F' ? 'pk-cell-lose' : (p.tier === 'S' ? 'pk-cell-win' : '');
      return `<td class="${cls}"><div style="font-weight:700;font-size:12.5px">${escapeHtml(p.name)}</div><div style="margin-top:4px;display:flex;gap:6px;align-items:center;flex-wrap:wrap"><span class="tier-badge tier-${p.tier}">${p.tier} · ${escapeHtml(p.tier_label)}</span><span class="mono" style="font-size:11px;color:var(--text-muted)">¥${p.price}</span></div></td>`;
    }).join('')}</tr>`;
  }).join('');

  document.getElementById('pkMatrixTable').innerHTML = `${headerHtml}<tbody>${rowsHtml}</tbody>`;
}

// ==================== E-COMMERCE LINK PARSE ====================
async function handleParseLink() {
  const txt = document.getElementById('ecomLinkInput').value.trim();
  const box = document.getElementById('linkResultBox');
  if (!txt) { showToast('请先粘贴淘宝 / 京东 / 抖音商品链接或口令'); return; }

  const btn = document.getElementById('parseLinkBtn');
  btn.disabled = true;
  box.className = 'link-result-box show';
  box.innerHTML = `<div style="color:var(--primary);font-weight:700">🔄 正在解析平台链接并提取整机配置...</div>`;

  try {
    const resp = await fetch('/api/parse-link', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url_or_text: txt, api_config: getActiveApiConfig() })
    });
    const res = await resp.json();
    currentSourceLabel = res.platform || '电商链接';
    document.getElementById('buildTitleInput').value = res.title || `${currentSourceLabel}整机`;
    if (res.quoted_price) document.getElementById('quotedPriceInput').value = res.quoted_price;
    document.getElementById('rawBuildText').value = res.raw_text || '';
    renderSlotInputs(res.slots || {});

    if (res.status === 'ok') {
      box.innerHTML = `<div style="color:var(--good);font-weight:700">✓ ${escapeHtml(res.platform)}识别成功 (${res.filled_count}/8 配件)</div><div style="margin-top:4px;color:var(--text-secondary)">${escapeHtml(res.message)}</div>`;
      await runAudit();
    } else {
      box.innerHTML = `
        <div style="color:var(--warn);font-weight:700">⚠️ ${escapeHtml(res.platform)}部分受限（已提取 ${res.filled_count}/8 配件）</div>
        <div style="margin-top:4px;color:var(--text-secondary)">${escapeHtml(res.message)}</div>
        <div style="display:flex;gap:8px;margin-top:8px;">
          <button class="btn btn-sm btn-primary" onclick="switchInputMode('ocr')">📷 转去截图识单补全</button>
          ${res.filled_count > 0 ? '<button class="btn btn-sm" onclick="runAudit()">先按已提取内容评估</button>' : ''}
        </div>
      `;
    }
  } catch (err) {
    box.innerHTML = `<div style="color:var(--danger);font-weight:700">解析失败：${escapeHtml(err.message)}</div>`;
  } finally {
    btn.disabled = false;
  }
}

// ==================== OCR SCREENSHOT UPLOAD ====================
async function handleOcrFile(file) {
  const card = document.getElementById('ocrResultCard');
  const reader = new FileReader();
  reader.onload = async ev => {
    const base64 = ev.target.result;
    const img = document.getElementById('ocrPreviewImg');
    img.src = base64;
    img.style.display = 'inline-block';

    card.className = 'ocr-mock-card show';
    card.innerHTML = `<div style="color:var(--primary);font-weight:700">🔄 正在识别配置单图片内容...</div>`;

    try {
      const resp = await fetch('/api/ocr', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_base64: base64,
          filename: file.name || 'screenshot.png',
          api_config: getActiveApiConfig()
        })
      });
      const res = await resp.json();
      if (!res.ok) {
        card.innerHTML = `
          <div style="color:var(--warn);font-weight:700">⚠️ 暂无法完成图片识别</div>
          <div style="margin-top:4px;color:var(--text-secondary)">${escapeHtml(res.error)}</div>
          <button class="btn btn-sm btn-primary" style="margin-top:8px" onclick="document.getElementById('openApiModalBtn').click()">🔑 立即设置识图 API 密钥</button>
        `;
        return;
      }

      currentSourceLabel = '截图识单';
      document.getElementById('buildTitleInput').value = res.title;
      if (res.quoted_price) document.getElementById('quotedPriceInput').value = res.quoted_price;
      document.getElementById('rawBuildText').value = res.raw_text;
      renderSlotInputs(res.slots);

      card.innerHTML = `
        <div style="color:var(--good);font-weight:700">✓ 识别成功（共提取 ${res.filled_count}/8 配件）</div>
        <div style="margin-top:4px;color:var(--text-secondary)">${escapeHtml(res.notes)}</div>
      `;
      await runAudit();
    } catch (err) {
      card.innerHTML = `<div style="color:var(--danger);font-weight:700">识图请求失败：${escapeHtml(err.message)}</div>`;
    }
  };
  reader.readAsDataURL(file);
}

// ==================== CHAT ====================
function renderChatIntro(r) {
  const prompts = ['自购散件自己装能省多少钱？', '为什么说这块主板和电源是不是丐版？', '这套配置跑本地 32B 大模型够用吗？', '如果预算砍掉 2000 应该优先改哪件？'];
  const qp = document.getElementById('quickPrompts');
  qp.innerHTML = prompts.map(q => `<button class="quick-chip">${q}</button>`).join('');
  qp.querySelectorAll('.quick-chip').forEach(b => b.addEventListener('click', () => sendChat(b.textContent)));

  document.getElementById('chatMessages').innerHTML = `
    <div class="msg agent">已完成「${escapeHtml(r.title)}」针对「${escapeHtml(r.scenario_label)}」场景的全面评估（${r.score}分）。你可以继续追问散件差价、换件建议，或告诉我你的新预算。</div>
  `;
}

async function sendChat(text) {
  if (!currentReport) return;
  const q = (text || document.getElementById('chatInput').value).trim();
  if (!q) return;
  document.getElementById('chatInput').value = '';
  const box = document.getElementById('chatMessages');
  box.innerHTML += `<div class="msg user">${escapeHtml(q)}</div>`;
  const pendingId = `msg_${Date.now()}`;
  box.innerHTML += `<div class="msg agent" id="${pendingId}">思考中...</div>`;
  box.scrollTop = box.scrollHeight;

  try {
    const resp = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        question: q,
        report: currentReport,
        history: chatHistory,
        api_config: getActiveApiConfig()
      })
    });
    const res = await resp.json();
    document.getElementById(pendingId).textContent = res.reply || '暂时无法回答，请稍后重试。';
    chatHistory.push({ role: 'user', content: q }, { role: 'assistant', content: res.reply || '' });
  } catch (err) {
    document.getElementById(pendingId).textContent = `对话请求失败：${err.message}`;
  }
  box.scrollTop = box.scrollHeight;
}

// ==================== REFERENCE LIBRARY ====================
async function loadKB(tab = 'mobo') {
  if (!kbCache) {
    const resp = await fetch('/api/kb');
    kbCache = await resp.json();
  }
  const meta = {
    mobo: {
      desc: '主板选型重点看「真实供电相数 + 散热装甲 + 板层与扩展」，避免用无马甲丐板强带高功耗处理器：',
      headers: ['型号', '芯片组', '供电规格', '散热与板层', '持续带载上限', '用料评级'],
      cols: r => [r.name, r.chipset, r.vrm, r.cooling_pcb, r.max_cpu_w, `<span class="tier-badge tier-${r.tier}">${r.tier} · ${r.tier_label}</span>`]
    },
    psu: {
      desc: '电源直接关系整机安全，重点看拓扑架构、ATX 3.x 原生显卡接口、安全评级与质保年限：',
      headers: ['型号', '额定/规范', '内部架构', '权威评级', '电容与质保', '安全评级'],
      cols: r => [r.name, r.spec, r.topology, r.rating, r.capacitor, `<span class="tier-badge tier-${r.tier}">${r.tier} · ${r.tier_label}</span>`]
    },
    ssd: {
      desc: '固态硬盘重点防无缓杂牌 QLC 掉速掉盘，优先选择原厂 TLC 颗粒、不混料抽奖的主流型号：',
      headers: ['型号', '闪存颗粒', '独立缓存', '换料/掉速风险', '参考均价', '推荐评级'],
      cols: r => [r.name, r.nand, r.dram, r.risk, r.price, `<span class="tier-badge tier-${r.tier}">${r.tier} · ${r.tier_label}</span>`]
    }
  }[tab];

  document.getElementById('kbDesc').textContent = meta.desc;
  document.getElementById('kbTable').innerHTML = `
    <thead><tr>${meta.headers.map(h => `<th>${h}</th>`).join('')}</tr></thead>
    <tbody>${kbCache[tab].map(row => `<tr>${meta.cols(row).map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody>
  `;
  document.querySelectorAll('[data-kb]').forEach(b => b.classList.toggle('btn-primary', b.dataset.kb === tab));
}

// ==================== PRESETS & BOOT ====================
function renderPresets() {
  const grid = document.getElementById('presetGrid');
  grid.innerHTML = presets.map(p => `
    <button class="preset-btn ${p.id === activePresetId ? 'active' : ''}" data-preset="${p.id}">
      <div class="preset-head">
        <span>${escapeHtml(p.title)}</span>
        <span class="mono" style="font-size:11.5px;color:var(--primary)">¥${p.quoted_price.toLocaleString()}</span>
      </div>
      <div class="preset-sub">${escapeHtml(p.source_label)} · 点击立即评估</div>
    </button>
  `).join('');

  grid.querySelectorAll('.preset-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const p = presets.find(x => x.id === btn.dataset.preset);
      if (!p) return;
      activePresetId = p.id;
      currentSourceLabel = p.source_label;
      document.getElementById('buildTitleInput').value = p.title;
      document.getElementById('quotedPriceInput').value = p.quoted_price;
      document.getElementById('rawBuildText').value = p.raw_text;
      document.getElementById('scenarioSelect').value = p.scenario;
      document.getElementById('customScenarioWrap').style.display = 'none';
      renderPresets();
      runAudit();
    });
  });
}

async function seedDefaultPkIfEmpty() {
  try {
    const saved = localStorage.getItem(STORAGE_PK_KEY);
    if (saved) {
      const arr = JSON.parse(saved);
      if (Array.isArray(arr) && arr.length >= 2) {
        pkReports = arr;
        document.getElementById('pkCountBadge').textContent = pkReports.length;
        return;
      }
    }
  } catch {}

  pkReports = [];
  for (const p of presets) {
    const resp = await fetch('/api/audit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title: p.title,
        source_label: p.source_label,
        raw_text: p.raw_text,
        quoted_price: p.quoted_price,
        scenario: p.scenario
      })
    });
    if (resp.ok) pkReports.push(await resp.json());
  }
  savePkList();
}

// ==================== NAVIGATION & EVENTS ====================
function switchMainView(view) {
  document.querySelectorAll('.nav-tab').forEach(t => t.classList.toggle('active', t.dataset.view === view));
  document.querySelectorAll('.view-section').forEach(v => v.classList.toggle('active', v.id === `view-${view}`));
  if (view === 'pk') renderPKView();
  if (view === 'kb') loadKB('mobo');
}

window.switchInputMode = function(mode) {
  currentMode = mode;
  document.querySelectorAll('.mini-tab').forEach(t => t.classList.toggle('active', t.dataset.mode === mode));
  document.getElementById('modeLinkWrap').style.display = mode === 'link' ? 'block' : 'none';
  document.getElementById('modeOcrWrap').style.display = mode === 'ocr' ? 'block' : 'none';
  document.getElementById('modeTextWrap').style.display = mode === 'text' ? 'block' : 'none';
  document.getElementById('modeSlotsWrap').style.display = mode === 'slots' ? 'block' : 'none';
};

function bindEvents() {
  document.querySelectorAll('.nav-tab').forEach(t => t.addEventListener('click', () => switchMainView(t.dataset.view)));
  document.querySelectorAll('.mini-tab').forEach(t => t.addEventListener('click', () => switchInputMode(t.dataset.mode)));

  document.querySelectorAll('[data-sample-link]').forEach(btn => {
    btn.addEventListener('click', () => {
      document.getElementById('ecomLinkInput').value = SAMPLE_LINKS[btn.dataset.sampleLink];
      handleParseLink();
    });
  });
  document.getElementById('parseLinkBtn').addEventListener('click', handleParseLink);

  // OCR dropzone & global Ctrl+V paste
  const drop = document.getElementById('ocrDropzone');
  const fileInp = document.getElementById('ocrFileInput');
  drop.addEventListener('click', () => fileInp.click());
  drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('dragover'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('dragover'));
  drop.addEventListener('drop', e => {
    e.preventDefault(); drop.classList.remove('dragover');
    if (e.dataTransfer.files[0]) handleOcrFile(e.dataTransfer.files[0]);
  });
  fileInp.addEventListener('change', e => { if (e.target.files[0]) handleOcrFile(e.target.files[0]); });
  document.addEventListener('paste', e => {
    const items = e.clipboardData && e.clipboardData.items;
    if (!items) return;
    for (const item of items) {
      if (item.type.startsWith('image/')) {
        switchInputMode('ocr');
        handleOcrFile(item.getAsFile());
        break;
      }
    }
  });

  // Optional User Budget Toggle
  function setBudgetEnabled(on) {
    budgetEnabled = on;
    document.getElementById('budgetPanelWrap').style.display = on ? 'block' : 'none';
    document.getElementById('budgetToggleBtn').classList.toggle('active', on);
    document.getElementById('budgetToggleState').textContent = on ? '已开启' : '未开启';
    if (on) document.getElementById('userBudgetInput').focus();
  }
  document.getElementById('budgetToggleBtn').addEventListener('click', () => setBudgetEnabled(!budgetEnabled));
  document.getElementById('clearBudgetBtn').addEventListener('click', () => {
    document.getElementById('userBudgetInput').value = '';
    setBudgetEnabled(false);
    runAudit();
  });
  document.querySelectorAll('.b-chip').forEach(chip => {
    chip.addEventListener('click', () => {
      document.getElementById('userBudgetInput').value = chip.dataset.budget;
      setBudgetEnabled(true);
      runAudit();
    });
  });

  // Scenario custom toggle
  document.getElementById('scenarioSelect').addEventListener('change', e => {
    const isCustom = e.target.value === 'custom';
    document.getElementById('customScenarioWrap').style.display = isCustom ? 'block' : 'none';
    if (isCustom) document.getElementById('customScenarioInput').focus();
    renderPipeline(4);
  });

  document.getElementById('runAuditBtn').addEventListener('click', () => runAudit());
  document.getElementById('addToPkBtn').addEventListener('click', () => {
    if (!currentReport) return;
    addReportToPk(currentReport);
    switchMainView('pk');
    showToast(`已将「${currentReport.title}」加入横向 PK`);
  });
  document.getElementById('gotoPkFromHeroBtn').addEventListener('click', () => switchMainView('pk'));
  document.getElementById('backToWorkBtn').addEventListener('click', () => switchMainView('workbench'));
  document.getElementById('resetDemoPkBtn').addEventListener('click', async () => {
    localStorage.removeItem(STORAGE_PK_KEY);
    await seedDefaultPkIfEmpty();
    renderPKView();
    showToast('已恢复默认 3 套对比方案');
  });

  document.getElementById('sendChatBtn').addEventListener('click', () => sendChat());
  document.getElementById('chatInput').addEventListener('keydown', e => { if (e.key === 'Enter') sendChat(); });
  document.querySelectorAll('[data-kb]').forEach(b => b.addEventListener('click', () => loadKB(b.dataset.kb)));
  document.getElementById('themeToggle').addEventListener('click', () => {
    const dark = document.documentElement.getAttribute('data-theme') === 'dark';
    document.documentElement.setAttribute('data-theme', dark ? '' : 'dark');
  });

  // API Modal
  const modal = document.getElementById('apiModalBackdrop');
  document.getElementById('openApiModalBtn').addEventListener('click', () => modal.classList.add('open'));
  document.getElementById('closeApiModalBtn').addEventListener('click', () => modal.classList.remove('open'));
  modal.addEventListener('click', e => { if (e.target === modal) modal.classList.remove('open'); });

  document.querySelectorAll('.prov-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.prov-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const p = PROVIDER_DEFAULTS[btn.dataset.prov];
      apiConfig.provider = btn.dataset.prov;
      document.getElementById('apiBaseUrl').value = p.url;
      document.getElementById('textModelInput').value = p.text;
      document.getElementById('visionModelInput').value = p.vision;
    });
  });

  function readApiModal() {
    return {
      provider: apiConfig.provider,
      base_url: document.getElementById('apiBaseUrl').value.trim(),
      api_key: document.getElementById('apiKeyInput').value.trim(),
      text_model: document.getElementById('textModelInput').value.trim(),
      vision_model: document.getElementById('visionModelInput').value.trim()
    };
  }

  document.getElementById('testApiBtn').addEventListener('click', async () => {
    const cfg = readApiModal();
    const hint = document.getElementById('apiTestHint');
    if (!cfg.api_key) { hint.textContent = '⚠️ 请先填写 API 密钥'; hint.style.color = 'var(--warn)'; return; }
    hint.textContent = '测试连接中...'; hint.style.color = 'var(--primary)';
    try {
      const resp = await fetch('/api/test-api', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_config: cfg })
      });
      const res = await resp.json();
      hint.textContent = res.ok ? `✅ ${res.message} · ${res.latency_ms}ms` : `❌ ${res.message}`;
      hint.style.color = res.ok ? 'var(--good)' : 'var(--danger)';
    } catch (e) {
      hint.textContent = `❌ 连接失败：${e.message}`; hint.style.color = 'var(--danger)';
    }
  });

  document.getElementById('saveApiBtn').addEventListener('click', () => {
    apiConfig = readApiModal();
    try { localStorage.setItem(STORAGE_API_KEY, JSON.stringify(apiConfig)); } catch {}
    updateApiStatusBadge();
    modal.classList.remove('open');
    showToast(apiConfig.api_key ? 'API 密钥已保存并启用' : '已清除密钥，将使用基础模式');
  });

  document.getElementById('clearApiBtn').addEventListener('click', () => {
    apiConfig.api_key = '';
    document.getElementById('apiKeyInput').value = '';
    try { localStorage.setItem(STORAGE_API_KEY, JSON.stringify(apiConfig)); } catch {}
    updateApiStatusBadge();
    document.getElementById('apiTestHint').textContent = '已清空密钥';
    showToast('已清空保存的 API 密钥');
  });
}

async function boot() {
  loadSavedApiConfig();
  bindEvents();

  const resp = await fetch('/api/presets');
  const data = await resp.json();
  presets = data.presets || [];

  if (presets.length) {
    const first = presets[0];
    activePresetId = first.id;
    currentSourceLabel = first.source_label;
    document.getElementById('buildTitleInput').value = first.title;
    document.getElementById('quotedPriceInput').value = first.quoted_price;
    document.getElementById('rawBuildText').value = first.raw_text;
    renderPresets();
    await runAudit();
    await seedDefaultPkIfEmpty();
  }
}

boot();

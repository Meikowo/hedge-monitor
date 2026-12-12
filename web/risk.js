const RISK_LABELS = {
  loss: "衍生品损失报道",
  margin_liquidity: "保证金与流动性风险",
  unauthorized: "超授权或未经授权开展",
  speculation: "偏离套保目的/投机化",
  regulatory: "监管整改/处罚/追责",
  internal_control: "审批或内控缺陷",
  disclosure: "衍生品会计与信息披露违规",
  other: "其他衍生品风险",
};

const SOURCE_LABELS = {
  SSE: "上海证券交易所",
  SZSE: "深圳证券交易所",
  CSRC: "中国证监会",
  CSRC_BUREAU: "证监会派出机构",
  CNINFO: "巨潮资讯",
  OTHER_OFFICIAL: "其他官方来源",
};

function asArray(value) {
  return Array.isArray(value) ? value : [];
}

function unique(values) {
  return [...new Set(values.filter(Boolean))];
}

function dateValue(value) {
  const text = String(value || "").slice(0, 10);
  return /^\d{4}-\d{2}-\d{2}$/.test(text) ? text : "";
}

function riskLabel(value) {
  return RISK_LABELS[value] || value || "其他衍生品风险";
}

function sourceLabel(value) {
  return SOURCE_LABELS[value] || value || "未披露来源";
}

function csvCell(value) {
  let text = value === null || value === undefined ? "" : String(value);
  if (/^[=+\-@]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

function normalizeOfficialCase(row, payload) {
  const relations = asArray(payload.documents).filter((item) => item.case_key === row.case_key);
  const sourceById = new Map(asArray(payload.sourceDocuments).map((item) => [item.source_doc_id, item]));
  const documents = relations.map((relation) => {
    const source = sourceById.get(relation.source_doc_id) || {};
    return {
      id: relation.source_doc_id,
      date: dateValue(source.publish_date),
      type: relation.relation_type || source.source_type || "official",
      title: source.title || "官方文档",
      sourceOrg: sourceLabel(source.source_org),
      url: source.document_url || "",
    };
  }).sort((a, b) => a.date.localeCompare(b.date));
  const evidence = asArray(payload.evidence)
    .filter((item) => item.case_key === row.case_key)
    .map((item) => ({
      id: item.id,
      field: item.field,
      page: item.page,
      quote: item.quote,
      value: item.extracted_value,
      url: item.source_url,
      verified: item.quote_verified === true && item.value_verified === true,
      sourceTitle: sourceById.get(item.source_doc_id)?.title || "官方证据",
    }));
  return {
    id: row.case_key,
    officialCaseKey: row.case_key,
    evidenceLevel: "official_verified",
    verificationStatus: row.need_review === true ? "官方来源／待复核" : "官方证据",
    date: dateValue(row.event_date || row.first_disclosure_date),
    company: row.company_name || "未命名公司",
    code: row.code || "",
    riskTypes: [riskLabel(row.risk_type)],
    instruments: asArray(row.instruments),
    underlyings: asArray(row.underlyings),
    amount: row.amount,
    currency: row.currency,
    unit: row.unit,
    regulatoryAction: row.regulatory_action || "未披露",
    outcome: row.outcome || "未披露",
    sourceOrg: documents[0]?.sourceOrg || "官方来源",
    status: row.case_status || "待复核",
    summary: row.summary || "暂无摘要",
    documents,
    evidence,
  };
}

function normalizeMediaReport(row, payload) {
  const sources = asArray(payload.sources)
    .filter((item) => item.media_key === row.media_key)
    .map((item) => ({
      id: item.source_key,
      date: dateValue(item.published_at),
      type: "媒体报道",
      title: item.title || "媒体报道",
      sourceOrg: item.publisher_name || item.source_domain || "具名媒体",
      url: item.url || "",
      excerpt: item.short_excerpt || "",
    }))
    .sort((a, b) => a.date.localeCompare(b.date));
  return {
    id: row.media_key,
    officialCaseKey: row.official_case_key || null,
    evidenceLevel: "media_unverified",
    verificationStatus: "媒体报道／未核实",
    date: dateValue(row.event_date),
    company: row.company_name || "未命名公司",
    code: row.code || "",
    riskTypes: [riskLabel(row.risk_type)],
    instruments: asArray(row.instruments),
    underlyings: asArray(row.underlyings),
    amount: null,
    currency: null,
    unit: null,
    regulatoryAction: "尚未找到官方监管文件",
    outcome: "等待官方文件或公司公告交叉核实",
    sourceOrg: sources[0]?.sourceOrg || "具名媒体",
    status: "媒体报道／未核实",
    summary: row.summary || sources[0]?.excerpt || "暂无摘要",
    documents: sources,
    evidence: [],
  };
}

function sameLikelyEvent(media, official) {
  return Boolean(media.officialCaseKey && media.officialCaseKey === official.id && media.code === official.code);
}

export function buildRiskRows(payload = {}) {
  const official = asArray(payload.cases).filter((row) => row.case_status !== "已排除")
    .map((row) => normalizeOfficialCase(row, payload));
  const media = asArray(payload.reports)
    .filter((row) => ["published", "corroborated"].includes(row.publish_status))
    .map((row) => normalizeMediaReport(row, payload))
    .filter((row) => {
      const linked = official.find((item) => sameLikelyEvent(row, item));
      if (!linked) return true;
      const urls = new Set(linked.documents.map((item) => item.url));
      linked.documents.push(...row.documents.filter((item) => !urls.has(item.url)));
      return false;
    });
  return [...official, ...media].sort((a, b) => (
    b.date.localeCompare(a.date) || a.company.localeCompare(b.company, "zh-CN")
  ));
}

export function filterRiskRows(rows, filters = {}) {
  const query = String(filters.search || "").trim().toLowerCase();
  return asArray(rows).filter((row) => {
    const searchable = [
      row.company, row.code, row.summary, row.sourceOrg,
      ...row.riskTypes, ...row.instruments, ...row.underlyings,
    ].join(" ").toLowerCase();
    return (!query || searchable.includes(query))
      && (!filters.year || filters.year === "all" || row.date.slice(0, 4) === filters.year)
      && (!filters.riskType || filters.riskType === "all" || row.riskTypes.includes(filters.riskType))
      && (!filters.source || filters.source === "all" || row.sourceOrg === filters.source)
      && (!filters.status || filters.status === "all" || row.status === filters.status)
      && (!filters.evidence || filters.evidence === "all" || row.evidenceLevel === filters.evidence);
  });
}

export function summarizeRiskRows(rows) {
  return {
    official: rows.filter((row) => row.evidenceLevel === "official_verified").length,
    media: rows.filter((row) => row.evidenceLevel === "media_unverified").length,
    companies: new Set(rows.map((row) => row.code).filter(Boolean)).size,
    loss: rows.filter((row) => row.riskTypes.some((type) => type.includes("衍生品损失"))).length,
  };
}

export function riskRowsToCsv(rows) {
  const headers = [
    "事件日期", "股票代码", "公司", "风险类型", "工具", "品种", "证据层级",
    "状态", "来源", "摘要", "金额", "币种", "单位", "监管措施", "处理结果", "来源链接",
  ];
  const body = rows.map((row) => [
    row.date, row.code, row.company, row.riskTypes.join(" / "), row.instruments.join(" / "),
    row.underlyings.join(" / "), row.verificationStatus, row.status, row.sourceOrg,
    row.summary, row.amount, row.currency, row.unit, row.regulatoryAction, row.outcome,
    row.documents.map((item) => item.url).filter(Boolean).join(" "),
  ]);
  return `\uFEFF${[headers, ...body].map((line) => line.map(csvCell).join(",")).join("\r\n")}`;
}

const browserState = {
  rows: [],
  payload: null,
  loadingPromise: null,
  filters: { search: "", year: "all", riskType: "all", source: "all", status: "all", evidence: "all" },
};

// Annual disclosures are facts, not case rows. The signed original values must
// never be summed across units, reports, or whole-report and business scopes.
const metrics = {
  reported_derivative_comprehensive_pnl: "综合损益",
  derivative_fv_change_pnl: "公允价值变动损益",
  derivative_disposal_investment_income: "处置投资收益",
  derivative_liability_fv: "期末衍生金融负债",
};
export function annualDisclosures(facts) {
  return asArray(facts).filter((f) => ["annual","semiannual"].includes(f.periodic_reports?.report_type)
    && f.periodic_reports.status === "extracted" && Object.hasOwn(metrics, f.metric_type)
    && f.value_origin === "reported" && (f.metric_type === "derivative_liability_fv"
      ? f.time_basis === "period_end" && Number(f.value) > 0
      : f.time_basis === "period" && Number(f.value) < 0) && f.value_verified === true
    && f.quote_verified === true && Number.isFinite(Number(f.value))
    && Number.isInteger(f.page) && f.page > 0 && f.raw_text?.trim() && f.periodic_reports.pdf_url)
    .map(f => ({...f, report:f.periodic_reports, label:metrics[f.metric_type] + " · " + ([f.scope, f.underlying].filter(Boolean).join("／")
      || (f.fact_level === "report" ? "报告整体" : "范围未细分"))}))
    .sort((a,b) => b.report.report_period.localeCompare(a.report.report_period)
      || a.report.code.localeCompare(b.report.code) || a.report_id.localeCompare(b.report_id) || a.id - b.id);
}

export function annualDisclosuresCsv(rows) {
  const cells = [["报告期","代码","公司","报告名称","披露日期","披露范围","披露金额","币种","单位","页码","原文","来源链接"],
    ...rows.map(f => [f.report.report_period,f.report.code,f.report.name,f.report.title,f.report.publish_date,
      f.label,Number(f.value),f.currency,f.unit,f.page,f.raw_text,f.report.pdf_url])];
  return "\uFEFF" + cells.map(row => row.map(v => typeof v === "number" ? String(v) : csvCell(v)).join(",")).join("\r\n");
}

export async function loadAnnualDisclosures(apiAll) {
  const facts = await apiAll("periodic_metric_items", {
    select:"id,report_id,metric_type,scope,underlying,fact_level,value,currency,unit,time_basis,value_origin,value_verified,quote_verified,page,raw_text,periodic_reports!inner(code,name,title,report_period,publish_date,pdf_url,report_type,status)",
    metric_type:"in.("+Object.keys(metrics).join(",")+")",
    or:"(and(metric_type.eq.derivative_liability_fv,time_basis.eq.period_end,value.gt.0),and(metric_type.neq.derivative_liability_fv,time_basis.eq.period,value.lt.0))",
    value_origin:"eq.reported",value_verified:"eq.true",quote_verified:"eq.true",
    "periodic_reports.report_type":"in.(annual,semiannual)","periodic_reports.status":"eq.extracted",order:"id.asc",
  });
  return annualDisclosures(facts);
}

let annualRows = null, annualRequest = null;
function visibleDisclosures() {
  const term = document.querySelector("#annual-loss-search").value.trim().toLowerCase();
  const kind = document.querySelector("#annual-loss-kind").value;
  return (annualRows || []).filter(f => (!kind || f.metric_type === kind) && [f.report.code,f.report.name,f.report.report_period,f.label]
    .join(" ").toLowerCase().includes(term));
}
function renderAnnual() {
  if (!annualRows) return;
  const rows = visibleDisclosures();
  document.querySelector("#annual-loss-status").textContent =
    `${new Set(rows.map(f=>f.report.code)).size} 家公司 · ${rows.length} 项披露 · 不跨口径加总`;
  document.querySelector("#annual-loss-table").hidden = !rows.length;
  document.querySelector("#annual-loss-export").disabled = !rows.length;
  document.querySelector("#annual-loss-body").innerHTML = rows.map(f => {
    const r = f.report, h = escapeHtml;
    const url = window.HedgeShell.safeExternalUrl(r.pdf_url);
    return `<tr><td data-label="报告期／公司"><strong>${h(r.name)}</strong><small class="cell-secondary">${h(r.code)} · ${h(r.report_period)}</small></td>
      <td data-label="披露范围">${h(f.label)}</td><td data-label="披露金额">${h(displayAmount({amount:f.value,currency:f.currency,unit:f.unit}))}</td>
      <td data-label="报告原文">${h(f.raw_text)}</td><td data-label="证据">${url ? `<a href="${h(url.split("#")[0])}#page=${f.page}" target="_blank" rel="noopener noreferrer">第 ${f.page} 页 ↗</a>` : `第 ${f.page} 页`}</td></tr>`;
  }).join("");
}
async function ensureAnnual() {
  if (annualRows) return renderAnnual();
  if (annualRequest) return annualRequest;
  document.querySelector("#annual-loss-status").textContent = "正在读取已核验的定期报告披露…";
  annualRequest = loadAnnualDisclosures(window.HedgeShell.apiAll).then(rows => {
    annualRows = rows;
    renderAnnual();
  }).catch(() => {
    document.querySelector("#annual-loss-status").textContent = "定期报告读取失败，请点击本标签重试。";
  }).finally(() => { annualRequest = null; });
  return annualRequest;
}

function escapeHtml(value) {
  if (typeof window !== "undefined" && window.HedgeShell?.escapeHtml) return window.HedgeShell.escapeHtml(value);
  return String(value ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#039;");
}

function renderBadges(values) {
  return values.length ? values.map((value) => `<span class="tag">${escapeHtml(value)}</span>`).join("") : '<span class="cell-secondary">未披露</span>';
}

function displayAmount(row) {
  if (row.amount === null || row.amount === undefined) return "未披露";
  return `${row.currency || ""} ${Number(row.amount).toLocaleString("zh-CN")} ${row.unit || ""}`.trim();
}

function renderTableRow(row) {
  const levelClass = row.evidenceLevel === "official_verified" ? "risk-level--official" : "risk-level--media";
  return `<tr class="data-row" tabindex="0" data-risk-row="${escapeHtml(row.id)}">
    <td data-label="事件日期"><span class="cell-primary">${escapeHtml(row.date || "—")}</span></td>
    <td class="company-cell" data-label="公司"><span class="cell-primary">${escapeHtml(row.company)}</span><span class="cell-secondary">${escapeHtml(row.code || "—")}</span></td>
    <td data-label="风险类型"><div class="tag-list">${renderBadges(row.riskTypes)}</div></td>
    <td data-label="工具 / 品种"><span class="cell-primary">${escapeHtml(unique([...row.underlyings, ...row.instruments]).join("、") || "未披露")}</span></td>
    <td data-label="证据层级"><span class="risk-level ${levelClass}">${escapeHtml(row.verificationStatus)}</span></td>
    <td data-label="状态"><span class="cell-primary">${escapeHtml(row.status)}</span></td>
    <td data-label="来源"><span class="cell-primary">${escapeHtml(row.sourceOrg)}</span><span class="cell-secondary">${row.documents.length} 个来源</span></td>
    <td data-label="详情"><button class="periodic-evidence-button" type="button" data-risk-row="${escapeHtml(row.id)}">查看详情</button></td>
  </tr>`;
}

function renderDetail(row) {
  const shell = window.HedgeShell;
  shell.openDrawer(row.company, `${row.code || "—"} · ${row.date || "—"}`, "RISK CASE");
  const documents = row.documents.length ? row.documents.map((item) => {
    const url = shell.safeExternalUrl(item.url);
    return `<article class="timeline-item"><div class="timeline-meta"><span>${escapeHtml(item.date || "—")}</span><span class="tag">${escapeHtml(item.type)}</span></div><h4>${escapeHtml(item.title)}</h4><p>${escapeHtml(item.excerpt || item.sourceOrg)}</p>${url ? `<a class="source-link" href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">打开来源 ↗</a>` : ""}</article>`;
  }).join("") : '<p class="drawer-empty">暂无来源文档。</p>';
  const evidence = row.evidence.length ? row.evidence.map((item) => `<blockquote class="evidence-quote"><small>${escapeHtml(item.field || "证据")} · 第 ${escapeHtml(item.page || "—")} 页${item.verified ? " · 已回验" : ""}</small>${escapeHtml(item.quote || "未提供引文")}</blockquote>`).join("") : '<p class="drawer-empty">媒体记录尚无官方逐字段证据。</p>';
  document.querySelector("#drawer-content").innerHTML = `
    <section class="drawer-section"><div class="detail-grid">
      <div class="detail-card"><span>证据层级</span><strong>${escapeHtml(row.verificationStatus)}</strong></div>
      <div class="detail-card"><span>风险状态</span><strong>${escapeHtml(row.status)}</strong></div>
      <div class="detail-card"><span>金额</span><strong>${escapeHtml(displayAmount(row))}</strong></div>
      <div class="detail-card"><span>来源</span><strong>${escapeHtml(row.sourceOrg)}</strong></div>
    </div></section>
    <section class="drawer-section"><h3 class="drawer-section-title">事件摘要</h3><p class="drawer-empty">${escapeHtml(row.summary)}</p>
      <div class="detail-line"><span>风险类型</span><strong>${escapeHtml(row.riskTypes.join(" / "))}</strong></div>
      <div class="detail-line"><span>工具与品种</span><strong>${escapeHtml(unique([...row.instruments, ...row.underlyings]).join(" / ") || "未披露")}</strong></div>
      <div class="detail-line"><span>监管措施</span><strong>${escapeHtml(row.regulatoryAction)}</strong></div>
      <div class="detail-line"><span>处理结果</span><strong>${escapeHtml(row.outcome)}</strong></div>
    </section>
    <section class="drawer-section"><h3 class="drawer-section-title">来源文档</h3><div class="timeline">${documents}</div></section>
    <section class="drawer-section"><h3 class="drawer-section-title">逐字段证据</h3>${evidence}</section>`;
}

function fillSelect(selector, values) {
  const select = document.querySelector(selector);
  if (!select) return;
  const current = select.value || "all";
  select.innerHTML = '<option value="all">全部</option>' + values.map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("");
  select.value = values.includes(current) ? current : "all";
}

function renderBrowser() {
  const rows = filterRiskRows(browserState.rows, browserState.filters);
  const metrics = summarizeRiskRows(browserState.rows);
  document.querySelector("#risk-official-count").textContent = metrics.official.toLocaleString("zh-CN");
  document.querySelector("#risk-media-count").textContent = metrics.media.toLocaleString("zh-CN");
  document.querySelector("#risk-company-count").textContent = metrics.companies.toLocaleString("zh-CN");
  document.querySelector("#risk-loss-count").textContent = metrics.loss.toLocaleString("zh-CN");
  document.querySelector("#nav-risk-count").textContent = browserState.rows.length.toLocaleString("zh-CN");
  document.querySelector("#risk-result-count").textContent = `${rows.length.toLocaleString("zh-CN")} 条风险记录`;
  document.querySelector("#risk-body").innerHTML = rows.map(renderTableRow).join("");
  document.querySelector("#risk-table-wrap").hidden = rows.length === 0;
  document.querySelector("#risk-empty").hidden = rows.length !== 0;
}

export async function loadPayload() {
  const apiAll = window.HedgeShell.apiAll;
  const [cases, sourceDocuments, documents, evidence, reports, sources] = await Promise.all([
    apiAll("derivative_risk_cases", { select: "case_key,code,company_name,event_date,first_disclosure_date,risk_type,instruments,underlyings,summary,amount,currency,unit,regulatory_action,outcome,case_status,need_review", order: "event_date.desc.nullslast,case_key.asc" }),
    apiAll("risk_source_documents", { select: "source_doc_id,source_org,source_type,title,publish_date,document_url", status: "eq.extracted", order: "publish_date.desc.nullslast,source_doc_id.asc" }),
    apiAll("risk_case_documents", { select: "case_key,source_doc_id,relation_type", order: "case_key.asc,source_doc_id.asc" }),
    apiAll("risk_case_evidence", { select: "id,case_key,source_doc_id,field,page,quote,extracted_value,source_url,quote_verified,value_verified", order: "case_key.asc,id.asc" }),
    apiAll("risk_media_reports", { select: "media_key,code,company_name,event_date,risk_type,instruments,underlyings,summary,verification_status,official_case_key,publish_status", publish_status: "in.(published,corroborated)", order: "event_date.desc,media_key.asc" }),
    apiAll("risk_media_report_sources", { select: "source_key,media_key,publisher_name,source_domain,title,published_at,url,short_excerpt,matched_derivative_terms,matched_risk_terms", order: "published_at.desc,source_key.asc" }),
  ]);
  return { cases, sourceDocuments, documents, evidence, reports, sources };
}

export async function activate() {
  if (browserState.payload) {
    renderBrowser();
    return browserState.rows;
  }
  if (browserState.loadingPromise) return browserState.loadingPromise;
  const loading = document.querySelector("#risk-loading");
  const error = document.querySelector("#risk-error");
  loading.hidden = false;
  error.hidden = true;
  browserState.loadingPromise = (async () => {
    try {
      browserState.payload = await loadPayload();
      browserState.rows = buildRiskRows(browserState.payload);
      fillSelect("#risk-year-filter", unique(browserState.rows.map((row) => row.date.slice(0, 4))).sort().reverse());
      fillSelect("#risk-type-filter", unique(browserState.rows.flatMap((row) => row.riskTypes)).sort((a, b) => a.localeCompare(b, "zh-CN")));
      fillSelect("#risk-source-filter", unique(browserState.rows.map((row) => row.sourceOrg).sort((a, b) => a.localeCompare(b, "zh-CN"))));
      fillSelect("#risk-status-filter", unique(browserState.rows.map((row) => row.status).sort((a, b) => a.localeCompare(b, "zh-CN"))));
      renderBrowser();
      return browserState.rows;
    } catch (loadError) {
      error.hidden = false;
      document.querySelector("#risk-error-message").textContent = loadError?.message || "风险案例数据读取失败";
      throw loadError;
    } finally {
      loading.hidden = true;
      browserState.loadingPromise = null;
    }
  })();
  return browserState.loadingPromise;
}

export async function refresh() {
  if (annualRequest) await annualRequest;
  annualRows = null;
  document.querySelector("#annual-loss-body").replaceChildren();
  document.querySelector("#annual-loss-table").hidden = true;
  document.querySelector("#annual-loss-export").disabled = true;
  if (!document.querySelector("#annual-loss-panel").hidden) await ensureAnnual();
  browserState.payload = null;
  browserState.rows = [];
  return activate();
}

export function bindRiskTabs(tabs, getPanel, onReports) {
  function select(tab) {
    for (const item of tabs) {
      const active = item === tab;
      item.setAttribute("aria-selected", String(active));
      item.tabIndex = active ? 0 : -1;
      getPanel(item.getAttribute("aria-controls")).hidden = !active;
    }
    if (tab.getAttribute("aria-controls") === "annual-loss-panel") onReports();
  }
  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => select(tab));
    tab.addEventListener("keydown", event => {
      const target = { ArrowLeft: (index + tabs.length - 1) % tabs.length,
        ArrowRight: (index + 1) % tabs.length, Home: 0, End: tabs.length - 1 }[event.key];
      if (!Number.isInteger(target)) return;
      event.preventDefault();
      tabs[target].focus();
      select(tabs[target]);
    });
  });
  select(tabs[0]);
}

function bindBrowserEvents() {
  bindRiskTabs(document.querySelectorAll(".risk-tabs [role=tab]"), id => document.getElementById(id),
    () => { if (!annualRows) void ensureAnnual(); });
  document.querySelector("#annual-loss-kind")?.addEventListener("change", renderAnnual);
  document.querySelector("#annual-loss-search")?.addEventListener("input", renderAnnual);
  document.querySelector("#annual-loss-export")?.addEventListener("click", () => {
    const rows = visibleDisclosures();
    if (rows.length) downloadCsv(annualDisclosuresCsv(rows), "periodic-risk-disclosures");
  });
  const bindings = [
    ["#risk-search", "input", "search"],
    ["#risk-year-filter", "change", "year"],
    ["#risk-type-filter", "change", "riskType"],
    ["#risk-source-filter", "change", "source"],
    ["#risk-status-filter", "change", "status"],
    ["#risk-evidence-filter", "change", "evidence"],
  ];
  bindings.forEach(([selector, eventName, key]) => document.querySelector(selector)?.addEventListener(eventName, (event) => {
    browserState.filters[key] = event.target.value;
    renderBrowser();
  }));
  document.querySelector("#risk-body")?.addEventListener("click", (event) => {
    const target = event.target.closest("[data-risk-row]");
    const row = browserState.rows.find((item) => item.id === target?.dataset.riskRow);
    if (row) renderDetail(row);
  });
  document.querySelector("#risk-export-button")?.addEventListener("click", () => {
    const rows = filterRiskRows(browserState.rows, browserState.filters);
    if (!rows.length) return window.HedgeShell.showToast("当前筛选没有可导出的风险记录");
    downloadCsv(riskRowsToCsv(rows), "hedge-risk-cases");
    window.HedgeShell.showToast(`已导出 ${rows.length.toLocaleString("zh-CN")} 条风险记录`);
  });
}

function downloadCsv(csv, name) {
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const href = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = href;
    link.download = `${name}-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(href);
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  window.HedgeRisk = Object.freeze({ activate, refresh });
  bindBrowserEvents();
}

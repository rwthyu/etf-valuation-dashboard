(async function () {
  let data = window.DASHBOARD_DATA;
  if (window.location.protocol === "http:" || window.location.protocol === "https:") {
    try {
      const resp = await fetch(`data/dashboard_data.json?t=${Date.now()}`, { cache: "no-store" });
      if (resp.ok) {
        data = await resp.json();
      }
    } catch (_) {
      // Fallback to window.DASHBOARD_DATA
    }
  }
  const tablesContainer = document.getElementById("tables-container");
  const macroBarsEl = document.getElementById("macro-bars");
  const categoryTabsEl = document.getElementById("category-tabs");
  const searchInput = document.getElementById("search-input");
  const sortSelect = document.getElementById("sort-select");
  const showLowConfToggle = document.getElementById("show-low-conf-toggle");

  if (!data) {
    return;
  }

  let activeCategory = "all";
  let searchQuery = "";
  let sortBy = "temp_asc";
  let showLowConfidence = false;

  function getVisibleIndices() {
    const all = data.indices || [];
    return showLowConfidence ? all : all.filter((i) => i.confidence !== "低");
  }

  // Header metadata
  function updateHeaderTitle() {
    const visibleCount = getVisibleIndices().length;
    document.getElementById("dashboard-title").textContent = `${visibleCount}指数温度：${data.title || "全球指数估值总表"}`;
  }
  updateHeaderTitle();
  document.getElementById("update-date-badge").textContent = `(${data.as_of_date || "--"})`;
  document.getElementById("last-sync-tag").textContent = `最近同步：${data.updated_at || "--"}`;

  function getZoneColor(val) {
    if (val === null || val === undefined || isNaN(val)) return { fill: "#cbd5e1", track: "#f1f5f9", rowClass: "zone-na" };
    if (val < 20) return { fill: "#7bc98f", track: "#e6f4ea", rowClass: "zone-cold" };
    if (val < 50) return { fill: "#f4cd50", track: "#fcf4d9", rowClass: "zone-cool" };
    if (val < 80) return { fill: "#f2994a", track: "#fdebd7", rowClass: "zone-warm" };
    return { fill: "#e65c65", track: "#fbdada", rowClass: "zone-hot" };
  }

  function renderGauge(containerId, value) {
    const el = document.getElementById(containerId);
    if (!el) return;
    const v = typeof value === "number" && !isNaN(value) ? Math.max(0, Math.min(100, value)) : null;
    // Arc from 210 deg to -30 deg (240 deg sweep) in standard math coords
    const cx = 105, cy = 88, r = 68;
    const startDeg = 210;
    const endDeg = -30;
    const degToRad = (d) => (d * Math.PI) / 180;

    function polar(deg, radius) {
      return {
        x: cx + radius * Math.cos(degToRad(deg)),
        y: cy - radius * Math.sin(degToRad(deg)),
      };
    }

    const pStart = polar(startDeg, r);
    const pEnd = polar(endDeg, r);
    const arcPath = `M ${pStart.x.toFixed(2)} ${pStart.y.toFixed(2)} A ${r} ${r} 0 1 1 ${pEnd.x.toFixed(2)} ${pEnd.y.toFixed(2)}`;

    let needleHtml = "";
    if (v !== null) {
      const needleDeg = startDeg - (v / 100) * 240;
      const tip = polar(needleDeg, r - 6);
      const baseL = polar(needleDeg + 90, 3.2);
      const baseR = polar(needleDeg - 90, 3.2);
      needleHtml = `
        <polygon points="${tip.x.toFixed(1)},${tip.y.toFixed(1)} ${baseL.x.toFixed(1)},${baseL.y.toFixed(1)} ${baseR.x.toFixed(1)},${baseR.y.toFixed(1)}" fill="#0f172a" />
        <circle cx="${cx}" cy="${cy}" r="5" fill="#0f172a" />
      `;
    }

    const tickMarks = [
      { val: 0, label: "0", offset: 14 },
      { val: 20, label: "20", offset: 15 },
      { val: 50, label: "50", offset: 15 },
      { val: 80, label: "80", offset: 15 },
      { val: 100, label: "100", offset: 15 },
    ]
      .map((t) => {
        const d = startDeg - (t.val / 100) * 240;
        const pos = polar(d, r + t.offset);
        return `<text x="${pos.x.toFixed(1)}" y="${(pos.y + 3).toFixed(1)}" text-anchor="middle" font-size="10" fill="#64748b">${t.label}</text>`;
      })
      .join("");

    const displayVal = v !== null ? v.toFixed(1) : "--";
    const gradId = `grad-${containerId}`;

    el.innerHTML = `
      <svg viewBox="0 0 210 130" width="210" height="130">
        <defs>
          <linearGradient id="${gradId}" x1="0%" y1="50%" x2="100%" y2="50%">
            <stop offset="0%" stop-color="#199e5b" />
            <stop offset="28%" stop-color="#8cc65b" />
            <stop offset="52%" stop-color="#f2c94c" />
            <stop offset="78%" stop-color="#eb8242" />
            <stop offset="100%" stop-color="#d63a49" />
          </linearGradient>
        </defs>
        <path d="${arcPath}" fill="none" stroke="url(#${gradId})" stroke-width="14" stroke-linecap="round" />
        ${tickMarks}
        ${needleHtml}
        <text x="${cx}" y="${cy + 30}" text-anchor="middle" font-size="25" font-weight="700" fill="#0f172a">${displayVal}<tspan font-size="13" font-weight="500" dx="2">°C</tspan></text>
      </svg>
    `;
  }

  function renderSummary() {
    const macro = data.macro || {};
    renderGauge("gauge-all-a", macro.all_a_temp);
    renderGauge("gauge-erp", macro.erp_temp);

    document.getElementById("market-status-text").textContent = macro.market_status || "--";

    const items = [
      {
        name: "沪深全A温度",
        pct: macro.all_a_temp,
        text: macro.all_a_temp != null ? `${macro.all_a_temp.toFixed(1)}°C` : "--",
      },
      {
        name: "股债利差温度",
        pct: macro.erp_temp,
        text: macro.erp_temp != null ? `${macro.erp_temp.toFixed(1)}°C` : "--",
      },
      {
        name: "格雷厄姆指数",
        pct: macro.graham_pct,
        text: macro.graham_index != null
          ? `${macro.graham_index.toFixed(2)}${macro.graham_pct != null ? ` (${macro.graham_pct.toFixed(1)}%)` : ""}`
          : "--",
      },
      {
        name: "巴菲特指数",
        pct: macro.buffett_pct,
        text: macro.buffett_index != null
          ? `${macro.buffett_index.toFixed(1)}%${macro.buffett_pct != null ? ` (${macro.buffett_pct.toFixed(1)}%)` : ""}`
          : "--",
      },
      {
        name: "中10年期国债",
        pct: macro.cn10y_pct,
        text: macro.cn10y != null
          ? `${macro.cn10y.toFixed(2)}%${macro.cn10y_pct != null ? ` (${macro.cn10y_pct.toFixed(1)}%)` : ""}`
          : "--",
      },
      {
        name: "美10年期国债",
        pct: macro.us10y_pct,
        text: macro.us10y != null
          ? `${macro.us10y.toFixed(2)}%${macro.us10y_pct != null ? ` (${macro.us10y_pct.toFixed(1)}%)` : ""}`
          : "--",
      },
    ];

    macroBarsEl.innerHTML = items
      .map((item) => {
        const pct = item.pct != null ? Math.max(4, Math.min(100, item.pct)) : 0;
        const color = getZoneColor(item.pct);
        return `
          <div class="macro-row">
            <div class="macro-name">${item.name}</div>
            <div class="macro-pill-track" style="background:${color.track}">
              <div class="macro-pill-fill" style="width:${pct}%; background:${color.fill}"></div>
              <span class="macro-pill-text">${item.text}</span>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderTabs() {
    const cats = data.categories || [];
    const visible = getVisibleIndices();
    const btns = [`<button class="tab-btn ${activeCategory === "all" ? "active" : ""}" data-category="all">全部 (${visible.length})</button>`];
    cats.forEach((cat) => {
      const catCount = visible.filter((i) => i.category === cat.id).length;
      btns.push(`<button class="tab-btn ${activeCategory === cat.id ? "active" : ""}" data-category="${cat.id}">${cat.name} (${catCount})</button>`);
    });
    categoryTabsEl.innerHTML = btns.join("");
    categoryTabsEl.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeCategory = btn.dataset.category;
        renderTabs();
        renderTables();
      });
    });
  }

  function formatNum(v, digits = 2, suffix = "") {
    if (v === null || v === undefined || isNaN(v)) return "—";
    return `${Number(v).toFixed(digits)}${suffix}`;
  }

  function renderPctCell(pct) {
    if (pct === null || pct === undefined || isNaN(pct)) return "—";
    const clamped = Math.max(0, Math.min(100, pct));
    const color = getZoneColor(clamped);
    return `
      <div class="pct-cell">
        <span class="mini-pie" style="background: conic-gradient(${color.fill} ${clamped}%, rgba(15,23,42,0.08) 0);"></span>
        <span>${clamped.toFixed(1)}%</span>
      </div>
    `;
  }

  function renderTrend(trend) {
    if (trend === "up") return `<span class="trend-up">↗</span>`;
    if (trend === "down") return `<span class="trend-down">↘</span>`;
    return `<span class="trend-flat">→</span>`;
  }

  function styleBadge(style) {
    const map = {
      成长: "badge-style-growth",
      平衡: "badge-style-balance",
      价值: "badge-style-value",
      周期: "badge-style-cycle",
      避险: "badge-style-gold",
    };
    return `<span class="badge ${map[style] || "badge-style-balance"}">${style || "—"}</span>`;
  }

  function confBadge(conf, years) {
    const map = {
      高: "badge-conf-high",
      中高: "badge-conf-midhigh",
      中: "badge-conf-mid",
      低: "badge-conf-low",
    };
    const title = years ? `历史数据约 ${years.toFixed(1)} 年` : "";
    return `<span class="badge ${map[conf] || "badge-conf-low"}" title="${title}">${conf || "—"}</span>`;
  }

  function sortItems(items) {
    const copy = [...items];
    const numOrInf = (v, desc = false) => (v == null || isNaN(v) ? (desc ? -Infinity : Infinity) : v);
    if (sortBy === "temp_asc") copy.sort((a, b) => numOrInf(a.temp) - numOrInf(b.temp));
    else if (sortBy === "temp_desc") copy.sort((a, b) => numOrInf(b.temp, true) - numOrInf(a.temp, true));
    else if (sortBy === "pe_pct_asc") copy.sort((a, b) => numOrInf(a.pe_pct) - numOrInf(b.pe_pct));
    else if (sortBy === "pb_pct_asc") copy.sort((a, b) => numOrInf(a.pb_pct) - numOrInf(b.pb_pct));
    else if (sortBy === "div_desc") copy.sort((a, b) => numOrInf(b.div_yield, true) - numOrInf(a.div_yield, true));
    return copy;
  }

  function renderTables() {
    const q = searchQuery.trim().toLowerCase();
    const cats = (data.categories || []).filter((c) => activeCategory === "all" || c.id === activeCategory);

    const visible = getVisibleIndices();
    const sections = cats
      .map((cat) => {
        let rows = visible.filter((item) => item.category === cat.id);
        if (q) {
          rows = rows.filter(
            (r) =>
              (r.name || "").toLowerCase().includes(q) ||
              (r.etf_in || "").toLowerCase().includes(q) ||
              (r.fund_out || "").toLowerCase().includes(q)
          );
        }
        if (rows.length === 0) return "";

        const hasSubgroups = rows.some((r) => r.subgroup);
        let bodyHtml = "";

        function renderRowHtml(r) {
          const z = getZoneColor(r.temp);
          const tempWidth = r.temp != null ? Math.max(2, Math.min(100, r.temp)) : 0;
          const tempText = r.temp != null ? `${r.temp.toFixed(1)}°C` : "—";
          return `
            <tr class="${z.rowClass}" title="数据源: ${r.data_source || "--"} | 回溯窗口: ${r.window_label || "--"} | 估值日期: ${r.val_date || "--"}">
              <td>${r.name}</td>
              <td>
                <div class="temp-cell">
                  <div class="temp-bar-track">
                    <div class="temp-bar-fill" style="width:${tempWidth}%; background:${z.fill}"></div>
                  </div>
                  <div class="temp-val-wrap">${tempText}${r.temp != null ? renderTrend(r.trend) : ""}</div>
                </div>
              </td>
              <td>${r.price != null ? `<span title="商品/ETF 现价">${r.price_unit === "$/oz" ? `$${r.price.toFixed(1)}/oz` : `$${r.price.toFixed(2)}`}</span>` : formatNum(r.pe, 2)}</td>
              <td>${r.price_pct != null ? renderPctCell(r.price_pct) : renderPctCell(r.pe_pct)}</td>
              <td>${formatNum(r.pb, 2)}</td>
              <td>${renderPctCell(r.pb_pct)}</td>
              <td>${formatNum(r.div_yield, 2, "%")}</td>
              <td>${formatNum(r.roe, 2, "%")}</td>
              <td>${r.etf_in && r.etf_in !== "—" ? `<span class="code-chip" data-copy="${r.etf_in}">${r.etf_in}</span>` : "—"}</td>
              <td>${r.fund_out && r.fund_out !== "—" ? `<span class="code-chip" data-copy="${r.fund_out}">${r.fund_out}</span>` : "—"}</td>
              <td><span class="badge badge-size">${r.size || "—"}</span></td>
              <td>${styleBadge(r.style)}</td>
              <td>${confBadge(r.confidence, r.history_years)}</td>
            </tr>
          `;
        }

        if (hasSubgroups) {
          const groupOrder = [];
          const groupMap = new Map();
          rows.forEach((r) => {
            const sg = r.subgroup || "其他行业";
            if (!groupMap.has(sg)) {
              groupMap.set(sg, []);
              groupOrder.push(sg);
            }
            groupMap.get(sg).push(r);
          });
          bodyHtml = groupOrder
            .map((sg) => {
              const sgRows = sortItems(groupMap.get(sg));
              return `<tr class="subgroup-row"><td colspan="13">${sg}</td></tr>` + sgRows.map(renderRowHtml).join("");
            })
            .join("");
        } else {
          bodyHtml = sortItems(rows).map(renderRowHtml).join("");
        }

        return `
          <section class="category-section">
            <div class="category-header">
              <h2>${cat.name}</h2>
              <span class="category-count">${rows.length} 个指数</span>
            </div>
            <div class="table-card">
              <table class="val-table">
                <thead>
                  <tr>
                    <th>指数名称</th>
                    <th>指数温度</th>
                    <th>PE</th>
                    <th>百分位</th>
                    <th>PB</th>
                    <th>百分位</th>
                    <th>股息率</th>
                    <th>ROE</th>
                    <th>场内</th>
                    <th>场外</th>
                    <th>规模</th>
                    <th>风格</th>
                    <th>置信度</th>
                  </tr>
                </thead>
                <tbody>${bodyHtml}</tbody>
              </table>
            </div>
          </section>
        `;
      })
      .filter(Boolean);

    tablesContainer.innerHTML = sections.length
      ? sections.join("")
      : `<div class="empty-state">没有匹配的指数记录</div>`;

    document.querySelectorAll(".code-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const code = chip.dataset.copy;
        if (navigator.clipboard) {
          navigator.clipboard.writeText(code);
        }
        showToast(`已复制代码 ${code}`);
      });
    });
  }

  function showToast(msg) {
    const toast = document.getElementById("toast");
    toast.textContent = msg;
    toast.classList.add("show");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => toast.classList.remove("show"), 1600);
  }

  searchInput.addEventListener("input", (e) => {
    searchQuery = e.target.value;
    renderTables();
  });

  sortSelect.addEventListener("change", (e) => {
    sortBy = e.target.value;
    renderTables();
  });

  if (showLowConfToggle) {
    showLowConfToggle.addEventListener("change", (e) => {
      showLowConfidence = e.target.checked;
      updateHeaderTitle();
      renderTabs();
      renderTables();
    });
  }

  renderSummary();
  renderTabs();
  renderTables();
})();

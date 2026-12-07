/* RoomLens WebUI —— 原生 JS，无构建 */
(() => {
  const $ = (id) => document.getElementById(id);
  const WEEKDAYS = ["", "周一", "周二", "周三", "周四", "周五", "周六", "周日"];
  const PERIOD_GROUPS = [
    { label: "上午", from: 1, to: 4 },
    { label: "下午", from: 5, to: 8 },
    { label: "晚上", from: 9, to: 12 },
  ];

  const state = {
    term: "",
    week: 1,
    weekday: 1,
    campus: "",
    building: "",
    periods: new Set([1, 2]),
    capacity: 0,
    keyword: "",
    view: "free",
    overview: null,
  };

  const api = async (path, params = {}) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== "" && v !== null && v !== undefined) qs.set(k, v);
    }
    const res = await fetch(`${path}?${qs}`);
    if (!res.ok) {
      const body = await res.text();
      throw new Error(`${res.status} ${body.slice(0, 160)}`);
    }
    return res.json();
  };

  // ---------------------------------------------------------------- 主题

  const THEME_KEY = "roomlens-theme";
  const prefersDark = () => window.matchMedia?.("(prefers-color-scheme: dark)").matches;

  function effectiveTheme() {
    const set = document.documentElement.dataset.theme;
    if (set === "dark" || set === "light") return set;
    return prefersDark() ? "dark" : "light";
  }

  function syncThemeIcon() {
    const btn = $("theme-toggle");
    if (!btn) return;
    const dark = effectiveTheme() === "dark";
    btn.textContent = dark ? "☀" : "☾";
    btn.title = dark ? "切到浅色" : "切到深色";
  }

  function initTheme() {
    try {
      const saved = localStorage.getItem(THEME_KEY);
      if (saved === "dark" || saved === "light") {
        document.documentElement.dataset.theme = saved;
      }
    } catch { /* 隐私模式下 localStorage 可能被禁 */ }
    syncThemeIcon();
    window.matchMedia?.("(prefers-color-scheme: dark)")
      .addEventListener?.("change", syncThemeIcon);
  }

  function toggleTheme() {
    const next = effectiveTheme() === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem(THEME_KEY, next); } catch { /* ignore */ }
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = next === "dark" ? "#0e1116" : "#f4f6f9";
    syncThemeIcon();
  }

  // ---------------------------------------------------------------- 轻提示

  let toastTimer = null;
  function toast(message, kind = "info") {
    let el = $("toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "toast";
      el.className = "toast";
      document.body.appendChild(el);
    }
    el.textContent = message;
    el.dataset.kind = kind;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 3200);
  }

  // ---------------------------------------------------------------- 初始化

  async function boot() {
    initTheme();
    bindEvents();
    try {
      const ov = await api("/api/overview");
      state.overview = ov;
      state.term = ov.term || "";
      state.week = ov.weeks?.length ? ov.weeks[0] : 1;
      readURL();
      renderMeta(ov);
      fillSelects(ov);
      applyStateToUI();
      await run();
    } catch (err) {
      $("result").innerHTML =
        `<div class="empty"><strong>后端还没数据</strong>${escapeHtml(err.message)}<br><br>
         先跑：<code>python -m roomlens seed</code>（演示数据）或
         <code>python -m roomlens crawl</code>（真抓取）</div>`;
    }
  }

  function renderMeta(ov) {
    const src = ov.source === "mock" ? "演示数据" : ov.source === "ecust-jsxsd" ? "教务系统" : "空库";
    const t = ov.today || {};
    const todayPill = t.week > 0
      ? `<span class="today-pill">今天 <b>第 ${t.week} 周 ${WEEKDAYS[t.weekday]}</b></span>`
      : "";
    $("meta").innerHTML = `
      ${todayPill}
      <span>数据源 <b>${src}</b></span>
      <span>教室 <b>${ov.classrooms}</b> 间</span>
      <span>占用 <b>${ov.occupancy}</b> 条</span>
      <span class="meta-updated">更新 <b>${ov.last_crawl || "—"}</b></span>`;
  }

  function fillSelects(ov) {
    const term = $("term");
    term.innerHTML = (ov.terms || []).map((t) => `<option>${t}</option>`).join("")
      || `<option>${ov.term || "无"}</option>`;

    const week = $("week");
    const weeks = ov.weeks?.length ? ov.weeks : [1];
    week.innerHTML = weeks.map((w) => `<option value="${w}">第 ${w} 周</option>`).join("");

    $("weekday").innerHTML = [1, 2, 3, 4, 5, 6, 7]
      .map((d) => `<option value="${d}">${WEEKDAYS[d]}</option>`).join("");

    const campus = $("campus");
    campus.innerHTML = `<option value="">全部校区</option>` +
      (ov.campuses || []).map((c) => `<option value="${c.id}">${c.name}</option>`).join("");

    // 教务系统不提供教室容量时，别让筛选框看起来能用
    const cap = $("capacity");
    if (cap) {
      cap.disabled = !ov.has_capacity;
      cap.placeholder = ov.has_capacity ? "0" : "教务无容量";
      cap.title = ov.has_capacity ? "" : "教务系统未返回容量数据";
    }

    refreshBuildings();
  }

  function refreshBuildings() {
    const ov = state.overview;
    const list = (ov?.buildings || []).filter(
      (b) => !state.campus || b.campus_id === state.campus
    );
    $("building").innerHTML = `<option value="">全部教学楼</option>` +
      list.map((b) => `<option value="${b.id}">${b.name}（${b.rooms}间）</option>`).join("");
  }

  /** 从地址栏恢复查询条件，链接可以直接分享给同学 */
  function readURL() {
    const q = new URLSearchParams(location.search);
    const set = (key, fn) => { const v = q.get(key); if (v) fn(v); };
    set("term", (v) => { state.term = v; });
    set("week", (v) => { state.week = +v || 1; });
    set("weekday", (v) => { state.weekday = +v || 1; });
    set("periods", (v) => {
      const ps = v.split(",").map(Number).filter((p) => p >= 1 && p <= 12);
      if (ps.length) state.periods = new Set(ps);
    });
    set("view", (v) => { if (v === "grid" || v === "free") state.view = v; });
    set("campus", (v) => { state.campus = v; });
    set("building", (v) => { state.building = v; });
    set("cap", (v) => { state.capacity = +v || 0; });
    set("kw", (v) => { state.keyword = v; });
  }

  function syncURL() {
    const q = new URLSearchParams();
    q.set("term", state.term);
    q.set("week", state.week);
    q.set("weekday", state.weekday);
    q.set("periods", [...state.periods].sort((a, b) => a - b).join(","));
    if (state.view !== "free") q.set("view", state.view);
    if (state.campus) q.set("campus", state.campus);
    if (state.building) q.set("building", state.building);
    if (state.capacity) q.set("cap", state.capacity);
    if (state.keyword) q.set("kw", state.keyword);
    history.replaceState(null, "", `?${q}`);
  }

  function applyStateToUI() {
    const opt = (id, value) => {
      const el = $(id);
      if ([...el.options].some((o) => o.value === String(value))) el.value = String(value);
    };
    opt("term", state.term);
    opt("week", state.week);
    opt("weekday", state.weekday);
    opt("campus", state.campus);
    refreshBuildings();
    opt("building", state.building);
    $("capacity").value = state.capacity || "";
    $("keyword").value = state.keyword || "";
    document.querySelectorAll(".tab").forEach((t) => {
      t.classList.toggle("active", t.dataset.view === state.view);
    });
    syncPeriodUI();
  }

  // ---------------------------------------------------------------- 事件

  function bindEvents() {
    $("theme-toggle").onclick = toggleTheme;
    $("today-btn").onclick = jumpToToday;
    $("term").onchange = () => { state.term = $("term").value; run(); };
    $("week").onchange = () => { state.week = +$("week").value; run(); };
    $("weekday").onchange = () => { state.weekday = +$("weekday").value; run(); };
    $("campus").onchange = () => {
      state.campus = $("campus").value;
      state.building = "";
      refreshBuildings();
      run();
    };
    $("building").onchange = () => { state.building = $("building").value; run(); };
    $("capacity").onchange = () => { state.capacity = +$("capacity").value || 0; run(); };
    $("search").onclick = () => run();

    let timer = null;
    $("keyword").oninput = () => {
      state.keyword = $("keyword").value.trim();
      clearTimeout(timer);
      timer = setTimeout(run, 260);
    };

    $("periods").addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-p]");
      if (!btn) return;
      const p = +btn.dataset.p;
      if (state.periods.has(p)) {
        if (state.periods.size === 1) return;
        state.periods.delete(p);
      } else {
        state.periods.add(p);
      }
      syncPeriodUI();
      run();
    });

    document.querySelectorAll("[data-preset]").forEach((btn) => {
      btn.onclick = () => {
        const [a, b] = btn.dataset.preset.split("-").map(Number);
        state.periods = new Set();
        for (let p = a; p <= b; p++) state.periods.add(p);
        syncPeriodUI();
        run();
      };
    });

    document.querySelectorAll(".tab").forEach((tab) => {
      tab.onclick = () => {
        document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
        tab.classList.add("active");
        state.view = tab.dataset.view;
        run();
      };
    });

    $("drawer-close").onclick = () => { $("drawer").hidden = true; };
    $("drawer").onclick = (e) => { if (e.target.id === "drawer") $("drawer").hidden = true; };
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") $("drawer").hidden = true;
    });
  }

  function syncPeriodUI() {
    document.querySelectorAll("#periods button[data-p]").forEach((btn) => {
      btn.classList.toggle("on", state.periods.has(+btn.dataset.p));
    });
  }

  /** 把周次 / 星期对齐到今天 */
  async function jumpToToday() {
    const btn = $("today-btn");
    btn.disabled = true;
    btn.classList.add("busy");
    try {
      const t = await api("/api/today", { term: state.term });

      if (t.week === null) {
        toast("不知道这学期第一周从哪天开始，请在 data/config.json 里设 term_start", "warn");
        return;
      }
      if (t.week < 1) {
        toast("学期还没开始，今天不属于任何教学周", "warn");
        return;
      }

      const weeks = state.overview?.weeks || [];
      if (weeks.length && !weeks.includes(t.week)) {
        toast(`今天是第 ${t.week} 周，但库里只有第 ${weeks[0]}–${weeks[weeks.length - 1]} 周的数据`, "warn");
        return;
      }

      state.week = t.week;
      state.weekday = t.weekday;
      applyStateToUI();
      await run();
      toast(`已定位到第 ${t.week} 周 ${WEEKDAYS[t.weekday]}（${t.date}）`, "ok");
    } catch (err) {
      toast(`定位失败：${err.message}`, "error");
    } finally {
      btn.disabled = false;
      btn.classList.remove("busy");
    }
  }

  // ---------------------------------------------------------------- 查询

  async function run() {
    if (!state.term) return;
    syncPeriodUI();
    syncURL();
    const periods = [...state.periods].sort((a, b) => a - b);
    $("hint").textContent = `${WEEKDAYS[state.weekday]} 第 ${periods.join("、")} 节`;
    $("result").className = "result" + (state.view === "grid" ? " grid-mode" : "");
    $("result").innerHTML = `<div class="loading"><div class="shimmer"></div></div>`;

    try {
      if (state.view === "free") {
        const data = await api("/api/free", {
          term: state.term, week: state.week, weekday: state.weekday,
          periods: periods.join(","), campus_id: state.campus,
          building_id: state.building, min_capacity: state.capacity,
          keyword: state.keyword, limit: 600,
        });
        renderSummary(data, periods);
        renderFree(data.rooms);
      } else {
        const data = await api("/api/grid", {
          term: state.term, week: state.week,
          campus_id: state.campus, building_id: state.building, limit_rooms: 300,
        });
        renderSummary({ day_total: data.rooms.length, count: data.rooms.length }, periods);
        renderGrid(data.rooms);
      }
    } catch (err) {
      $("result").innerHTML = `<div class="empty"><strong>查询失败</strong>${escapeHtml(err.message)}</div>`;
    }
  }

  function renderSummary(data, periods) {
    if (state.view === "grid") {
      $("summary").innerHTML = `
        <span class="pill">第 <b>${state.week}</b> 周 · ${WEEKDAYS[state.weekday]}</span>
        <span class="pill">网格 <b>${data.count}</b> 间教室 × 12 节</span>
        <span class="pill">红格 = 有课，空白 = 空闲</span>`;
      return;
    }
    $("summary").innerHTML = `
      <span class="pill">第 <b>${state.week}</b> 周 · ${WEEKDAYS[state.weekday]}</span>
      <span class="pill">空闲 <b>${data.count}</b> 间 / 全天可用 <b>${data.day_total}</b> 间</span>
      <span class="pill">节次 <b>${periods.join("、")}</b></span>`;
  }

  function renderFree(rooms) {
    if (!rooms.length) {
      $("result").innerHTML = `<div class="empty"><strong>这个时段没有完全空闲的教室</strong>
        换个节次组合、放宽容量或换教学楼再试。</div>`;
      return;
    }
    $("result").innerHTML = rooms.map((r) => `
      <article class="room" data-id="${escapeAttr(r.id)}" data-name="${escapeAttr(r.classroom_name)}">
        <h3>${escapeHtml(r.classroom_name)}<small>${escapeHtml(r.building_name)}</small></h3>
        <div class="loc">${escapeHtml(r.campus_name)}${r.capacity ? ` · ${r.capacity} 座` : ""}</div>
        <div class="tags">
          <span class="tag ok">空闲</span>
          ${[...state.periods].sort((a,b)=>a-b).map((p) => `<span class="tag">${p} 节</span>`).join("")}
        </div>
      </article>`).join("");

    $("result").querySelectorAll(".room").forEach((el) => {
      el.onclick = () => openRoom(el.dataset.id, el.dataset.name);
    });
  }

  function renderGrid(rooms) {
    if (!rooms.length) {
      $("result").innerHTML = `<div class="empty"><strong>没有教室数据</strong>先抓取或导入。</div>`;
      return;
    }
    const periods = Array.from({ length: 12 }, (_, i) => i + 1);
    const head = periods.map((p) => {
      const g = PERIOD_GROUPS.find((x) => p >= x.from && p <= x.to);
      return `<th title="${g.label}">${p}</th>`;
    }).join("");

    const body = rooms.map((room) => {
      const cells = periods.map((p) => {
        const slot = room.slots.find((s) => s.weekday === state.weekday && s.period === p);
        if (slot?.busy) {
          return `<td class="busy" title="${escapeAttr(slot.course)}">${escapeHtml(short(slot.course, 8))}</td>`;
        }
        return `<td class="free"></td>`;
      }).join("");
      return `<tr>
        <td class="room-col" data-id="${escapeAttr(room.id)}" data-name="${escapeAttr(room.classroom_name)}">
          ${escapeHtml(room.classroom_name)}
        </td>${cells}</tr>`;
    }).join("");

    $("result").innerHTML = `
      <div class="grid-wrap">
        <table class="grid">
          <thead><tr><th class="room-col">教室</th>${head}</tr></thead>
          <tbody>${body}</tbody>
        </table>
      </div>`;

    $("result").querySelectorAll("td.room-col").forEach((td) => {
      td.onclick = () => openRoom(td.dataset.id, td.dataset.name);
    });
  }

  // ---------------------------------------------------------------- 教室详情

  async function openRoom(id, name) {
    $("drawer").hidden = false;
    $("drawer-title").textContent = name || "教室详情";
    $("drawer-body").innerHTML = `<div class="loading"><div class="shimmer"></div></div>`;
    try {
      const data = await api("/api/room", {
        classroom_id: id, term: state.term, week: state.week,
      });
      $("drawer-body").innerHTML = renderWeek(data.slots);
    } catch (err) {
      $("drawer-body").innerHTML = `<div class="empty">${escapeHtml(err.message)}</div>`;
    }
  }

  function renderWeek(slots) {
    const grid = {};
    for (const s of slots) {
      for (let p = s.period_start; p <= s.period_end; p++) {
        grid[`${s.weekday}-${p}`] = s;
      }
    }
    const rows = [];
    for (let p = 1; p <= 12; p++) {
      const group = PERIOD_GROUPS.find((g) => p >= g.from && p <= g.to);
      const cells = [1, 2, 3, 4, 5, 6, 7].map((d) => {
        const s = grid[`${d}-${p}`];
        if (!s) return `<td class="f">·</td>`;
        const text = [s.course, s.teacher].filter(Boolean).join(" ");
        return `<td class="b" title="${escapeAttr(s.raw || text)}">${escapeHtml(short(text, 14))}</td>`;
      }).join("");
      rows.push(`<tr><th>${p}<br><small>${group.label}</small></th>${cells}</tr>`);
    }
    return `<table class="week-table">
      <thead><tr><th>节</th>${[1,2,3,4,5,6,7].map((d) => `<th>${WEEKDAYS[d]}</th>`).join("")}</tr></thead>
      <tbody>${rows.join("")}</tbody></table>
      <p class="hint" style="margin-top:12px">空白 = 空闲；红色 = 有课。</p>`;
  }

  // ---------------------------------------------------------------- 工具

  const escapeHtml = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
  const escapeAttr = escapeHtml;
  const short = (s, n) => (s && s.length > n ? s.slice(0, n) + "…" : s || "");

  boot();
})();

/* RoomLens GitHub Pages 演示 —— 纯前端，数据来自 demo.json，没有后端。 */
(() => {
  const $ = (id) => document.getElementById(id);
  const WEEKDAYS = ["", "周一", "周二", "周三", "周四", "周五", "周六", "周日"];
  const PERIOD_GROUPS = [
    { label: "上午", from: 1, to: 4 },
    { label: "下午", from: 5, to: 8 },
    { label: "晚上", from: 9, to: 12 },
  ];
  const TERM_START = "2026-09-07";   // 与 roomlens/termdate.py 保持一致

  const state = {
    week: 0, weekday: 1, campus: "", building: "",
    periods: new Set([1, 2]), keyword: "", view: "free",
  };

  let DATA = null;
  let rooms = [];
  let busyByWeek = {};
  let maxWeek = 0;

  // ---------------------------------------------------------------- 主题

  const prefersDark = () => window.matchMedia?.("(prefers-color-scheme: dark)").matches;
  function effectiveTheme() {
    const set = document.documentElement.dataset.theme;
    return set === "dark" || set === "light" ? set : (prefersDark() ? "dark" : "light");
  }
  function syncThemeIcon() {
    const btn = $("theme-toggle");
    if (!btn) return;
    const dark = effectiveTheme() === "dark";
    btn.textContent = dark ? "☀" : "☾";
    btn.title = dark ? "切到浅色" : "切到深色";
  }
  function toggleTheme() {
    const next = effectiveTheme() === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("roomlens-theme", next); } catch { /* ignore */ }
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = next === "dark" ? "#0e1116" : "#f4f6f9";
    syncThemeIcon();
  }

  // ---------------------------------------------------------------- 提示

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

  // ---------------------------------------------------------------- 加载

  async function boot() {
    syncThemeIcon();
    $("theme-toggle").onclick = toggleTheme;

    try {
      DATA = await fetch("./demo.json").then((r) => r.json());
    } catch (err) {
      $("result").innerHTML =
        `<div class="empty"><strong>演示数据没加载出来</strong>${escapeHtml(String(err))}</div>`;
      return;
    }

    rooms = DATA.rooms.map((r) => ({
      ...r,
      building_name: DATA.buildings.find((b) => b.id === r.building_id)?.name || r.building_id || "—",
      campus_name: DATA.campuses.find((c) => c.id === r.campus_id)?.name || r.campus_id || "—",
    }));

    buildIndex();
    fillSelects();
    bindEvents();

    state.week = DATA.weeks[0];
    state.weekday = 1;
    applyStateToUI();
    render();
    fillStats();
  }

  function buildIndex() {
    // busyByWeek[week] : Map("roomIdx|weekday|period" -> course)
    busyByWeek = {};
    for (const [ri, week, wd, ps, pe, course] of DATA.occ) {
      const m = (busyByWeek[week] ||= new Map());
      for (let p = ps; p <= pe; p++) {
        const k = `${ri}|${wd}|${p}`;
        if (!m.has(k)) m.set(k, course);
      }
    }
    maxWeek = Math.max(...DATA.weeks);
  }

  function fillStats() {
    const el = $("hero-stats");
    if (!el) return;
    const lis = el.querySelectorAll("li b");
    if (lis[0]) lis[0].textContent = String(rooms.length);
    if (lis[1]) lis[1].textContent = DATA.occ.length.toLocaleString("zh-CN");
    if (lis[2]) lis[2].textContent = String(DATA.campuses.length);
    if (lis[3]) lis[3].textContent = String(DATA.weeks.length);
    const note = $("demo-note");
    if (note) note.textContent = DATA.note;
  }

  function fillSelects() {
    $("week").innerHTML = DATA.weeks
      .map((w) => `<option value="${w}">第 ${w} 周</option>`).join("");
    $("weekday").innerHTML = [1, 2, 3, 4, 5, 6, 7]
      .map((d) => `<option value="${d}">${WEEKDAYS[d]}</option>`).join("");
    $("campus").innerHTML = `<option value="">全部校区</option>` +
      DATA.campuses.map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
    refreshBuildings();
  }

  function refreshBuildings() {
    const list = DATA.buildings.filter(
      (b) => !state.campus || b.campus_id === state.campus
    );
    $("building").innerHTML = `<option value="">全部教学楼</option>` +
      list.map((b) => `<option value="${b.id}">${b.name}</option>`).join("");
  }

  function applyStateToUI() {
    const opt = (id, value) => {
      const el = $(id);
      if ([...el.options].some((o) => o.value === String(value))) el.value = String(value);
    };
    opt("week", state.week);
    opt("weekday", state.weekday);
    opt("campus", state.campus);
    refreshBuildings();
    opt("building", state.building);
    $("keyword").value = state.keyword;
    document.querySelectorAll(".tab").forEach((t) => {
      t.classList.toggle("active", t.dataset.view === state.view);
    });
    syncPeriodUI();
  }

  function syncPeriodUI() {
    document.querySelectorAll("#periods button[data-p]").forEach((btn) => {
      btn.classList.toggle("on", state.periods.has(+btn.dataset.p));
    });
  }

  // ---------------------------------------------------------------- 事件

  function bindEvents() {
    $("week").onchange = () => { state.week = +$("week").value; render(); };
    $("weekday").onchange = () => { state.weekday = +$("weekday").value; render(); };
    $("campus").onchange = () => {
      state.campus = $("campus").value;
      state.building = "";
      refreshBuildings();
      render();
    };
    $("building").onchange = () => { state.building = $("building").value; render(); };

    let timer = null;
    $("keyword").oninput = () => {
      state.keyword = $("keyword").value.trim();
      clearTimeout(timer);
      timer = setTimeout(render, 200);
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
      render();
    });

    document.querySelectorAll("[data-preset]").forEach((btn) => {
      btn.onclick = () => {
        const [a, b] = btn.dataset.preset.split("-").map(Number);
        state.periods = new Set();
        for (let p = a; p <= b; p++) state.periods.add(p);
        syncPeriodUI();
        render();
      };
    });

    document.querySelectorAll(".tab").forEach((tab) => {
      tab.onclick = () => {
        document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
        tab.classList.add("active");
        state.view = tab.dataset.view;
        render();
      };
    });

    $("today-btn").onclick = jumpToToday;

    $("drawer-close").onclick = () => { $("drawer").hidden = true; };
    $("drawer").onclick = (e) => { if (e.target.id === "drawer") $("drawer").hidden = true; };
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") $("drawer").hidden = true;
    });
  }

  function jumpToToday() {
    const now = new Date();
    const start = new Date(`${TERM_START}T00:00:00`);
    const days = Math.floor((now - start) / 86400000);
    const week = days < 0 ? 0 : Math.floor(days / 7) + 1;
    const weekday = now.getDay() === 0 ? 7 : now.getDay();

    if (week < 1) {
      toast("学期还没开始", "warn");
      return;
    }
    if (!DATA.weeks.includes(week)) {
      toast(`今天是第 ${week} 周，演示数据只放了第 ${DATA.weeks[0]}–${maxWeek} 周`, "warn");
      return;
    }
    state.week = week;
    state.weekday = weekday;
    applyStateToUI();
    render();
    toast(`已定位到第 ${week} 周 ${WEEKDAYS[weekday]}`, "ok");
  }

  // ---------------------------------------------------------------- 查询

  function matchRoom(r) {
    if (state.campus && r.campus_id !== state.campus) return false;
    if (state.building && r.building_id !== state.building) return false;
    if (state.keyword) {
      const kw = state.keyword.toLowerCase();
      if (!r.name.toLowerCase().includes(kw)
        && !r.building_name.toLowerCase().includes(kw)) return false;
    }
    return true;
  }

  function freeRooms() {
    const busy = busyByWeek[state.week] || new Map();
    const periods = [...state.periods];
    return rooms
      .map((r, idx) => ({ ...r, idx }))
      .filter((r) => {
        if (!matchRoom(r)) return false;
        return periods.every((p) => !busy.has(`${r.idx}|${state.weekday}|${p}`));
      });
  }

  function render() {
    syncPeriodUI();
    const periods = [...state.periods].sort((a, b) => a - b);
    $("hint").textContent = `${WEEKDAYS[state.weekday]} 第 ${periods.join("、")} 节`;
    $("result").className = "result" + (state.view === "grid" ? " grid-mode" : "");

    if (state.view === "free") {
      const list = freeRooms();
      const allDay = list.filter((r) => {
        const busy = busyByWeek[state.week] || new Map();
        for (let p = 1; p <= 12; p++) {
          if (busy.has(`${r.idx}|${state.weekday}|${p}`)) return false;
        }
        return true;
      }).length;
      renderSummary(list.length, allDay, periods);
      renderCards(list);
    } else {
      const list = rooms
        .map((r, idx) => ({ ...r, idx }))
        .filter(matchRoom);
      renderSummary(list.length, list.length, periods, true);
      renderGrid(list);
    }
  }

  function renderSummary(count, dayTotal, periods, isGrid = false) {
    if (isGrid) {
      $("summary").innerHTML = `
        <span class="pill">第 <b>${state.week}</b> 周 · ${WEEKDAYS[state.weekday]}</span>
        <span class="pill">网格 <b>${count}</b> 间教室 × 12 节</span>
        <span class="pill">红格 = 有课，空白 = 空闲</span>`;
      return;
    }
    $("summary").innerHTML = `
      <span class="pill">第 <b>${state.week}</b> 周 · ${WEEKDAYS[state.weekday]}</span>
      <span class="pill">空闲 <b>${count}</b> 间 / 全天可用 <b>${dayTotal}</b> 间</span>
      <span class="pill">节次 <b>${periods.join("、")}</b></span>`;
  }

  function renderCards(list) {
    if (!list.length) {
      $("result").innerHTML = `<div class="empty"><strong>这个时段没有完全空闲的教室</strong>
        换个节次组合或放宽条件再试。</div>`;
      return;
    }
    $("result").innerHTML = list.slice(0, 300).map((r) => `
      <article class="room" data-idx="${r.idx}" data-name="${escapeAttr(r.name)}">
        <h3>${escapeHtml(r.name)}<small>${escapeHtml(r.building_name)}</small></h3>
        <div class="loc">${escapeHtml(r.campus_name)}</div>
        <div class="tags">
          <span class="tag ok">空闲</span>
          ${[...state.periods].sort((a, b) => a - b).map((p) => `<span class="tag">${p} 节</span>`).join("")}
        </div>
      </article>`).join("");

    $("result").querySelectorAll(".room").forEach((el) => {
      el.onclick = () => openRoom(+el.dataset.idx, el.dataset.name);
    });
  }

  function renderGrid(list) {
    if (!list.length) {
      $("result").innerHTML = `<div class="empty"><strong>没有教室</strong></div>`;
      return;
    }
    const busy = busyByWeek[state.week] || new Map();
    const head = Array.from({ length: 12 }, (_, i) => `<th>${i + 1}</th>`).join("");
    const body = list.slice(0, 200).map((r) => {
      const cells = Array.from({ length: 12 }, (_, i) => {
        const course = busy.get(`${r.idx}|${state.weekday}|${i + 1}`);
        return course
          ? `<td class="busy" title="${escapeAttr(course)}">${escapeHtml(short(course, 8))}</td>`
          : `<td class="free"></td>`;
      }).join("");
      return `<tr><td class="room-col" data-idx="${r.idx}" data-name="${escapeAttr(r.name)}">${escapeHtml(r.name)}</td>${cells}</tr>`;
    }).join("");

    $("result").innerHTML = `
      <div class="grid-wrap">
        <table class="grid">
          <thead><tr><th class="room-col">教室</th>${head}</tr></thead>
          <tbody>${body}</tbody>
        </table>
      </div>`;

    $("result").querySelectorAll("td.room-col").forEach((td) => {
      td.onclick = () => openRoom(+td.dataset.idx, td.dataset.name);
    });
  }

  // ---------------------------------------------------------------- 详情

  function openRoom(idx, name) {
    $("drawer").hidden = false;
    $("drawer-title").textContent = name || "教室详情";
    const busy = busyByWeek[state.week] || new Map();

    const rows = [];
    for (let p = 1; p <= 12; p++) {
      const g = PERIOD_GROUPS.find((x) => p >= x.from && p <= x.to);
      const cells = [1, 2, 3, 4, 5, 6, 7].map((d) => {
        const course = busy.get(`${idx}|${d}|${p}`);
        return course
          ? `<td class="b" title="${escapeAttr(course)}">${escapeHtml(short(course, 14))}</td>`
          : `<td class="f">·</td>`;
      }).join("");
      rows.push(`<tr><th>${p}<br><small>${g.label}</small></th>${cells}</tr>`);
    }

    $("drawer-body").innerHTML = `<table class="week-table">
      <thead><tr><th>节</th>${[1, 2, 3, 4, 5, 6, 7].map((d) => `<th>${WEEKDAYS[d]}</th>`).join("")}</tr></thead>
      <tbody>${rows.join("")}</tbody></table>
      <p class="hint" style="margin-top:12px">空白 = 空闲；红色 = 有课。第 ${state.week} 周。</p>`;
  }

  // ---------------------------------------------------------------- 工具

  const escapeHtml = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
  const escapeAttr = escapeHtml;
  const short = (s, n) => (s && s.length > n ? s.slice(0, n) + "…" : s || "");

  boot();
})();

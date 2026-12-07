/**
 * 验证 GitHub Pages 展示页：数据加载、查询、今天、主题、移动端。
 * 用法：node probe/verify_docs.mjs
 * 前置：python -m http.server 8788 --directory docs
 *       chrome --headless=new --remote-debugging-port=9223
 */
const CDP = "http://127.0.0.1:9223";
const PAGE = process.env.PAGE_URL || "http://127.0.0.1:8788/";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  // 先开空白页：如果直接在 /json/new 里带 URL，页面会在我们关掉缓存之前就开始加载
  const target = await (await fetch(`${CDP}/json/new?about:blank`, { method: "PUT" })).json();
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  let seq = 0;
  const pending = new Map();
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  });
  await new Promise((r) => ws.addEventListener("open", r, { once: true }));

  const send = (method, params = {}) =>
    new Promise((res) => { const id = ++seq; pending.set(id, res); ws.send(JSON.stringify({ id, method, params })); });
  const ev = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (r.result?.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails).slice(0, 260));
    return r.result?.result?.value;
  };

  await send("Page.enable");
  await send("Runtime.enable");
  await send("Network.enable");
  await send("Network.setCacheDisabled", { cacheDisabled: true });
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await send("Page.navigate", { url: PAGE });

  for (let i = 0; i < 60; i++) {
    if ((await ev(`document.querySelectorAll('.room').length`)) > 0) break;
    await sleep(250);
  }

  const results = [];
  const check = (label, actual, expected) => {
    const ok = JSON.stringify(actual) === JSON.stringify(expected);
    results.push({ label, ok });
    console.log(`${ok ? "PASS" : "FAIL"}  ${label}  actual=${JSON.stringify(actual)}`);
  };

  const stats = await ev(`[...document.querySelectorAll('#hero-stats b')].map(e=>e.textContent)`);
  console.log(`       hero stats = ${JSON.stringify(stats)}`);
  check("教室数", stats[0], "212");
  check("排课记录数（全量）", stats[1], "26,053");
  check("周次数（全量）", stats[3], "16");

  // 默认应落在今天所在的周（第 14 周）
  check("默认周次=今天所在周", await ev(`document.getElementById('week').value`), "14");

  const occLoaded = await ev(`
    performance.getEntriesByType('resource').filter(r => r.name.includes('/occ/')).map(r => r.name.split('/').pop())
  `, true);
  console.log(`       已加载周文件 = ${JSON.stringify(occLoaded)}`);
  check("只懒加载当前周", occLoaded.length, 1);

  const cards = await ev(`document.querySelectorAll('.room').length`);
  console.log(`       第14周周一 1-2节 空闲 ${cards} 间`);
  check("有空闲教室", cards > 40, true);

  // 换周次（触发第二周的懒加载）
  await ev(`(()=>{const s=document.getElementById('week');s.value='15';s.dispatchEvent(new Event('change'));})()`);
  await sleep(1200);
  check("切到第15周", await ev(`document.getElementById('week').value`), "15");
  const cards15 = await ev(`document.querySelectorAll('.room').length`);
  console.log(`       第15周周一 1-2节 空闲 ${cards15} 间`);
  check("第15周也有数据", cards15 > 0, true);
  const occLoaded2 = await ev(`
    performance.getEntriesByType('resource').filter(r => r.name.includes('/occ/')).map(r => r.name.split('/').pop())
  `, true);
  console.log(`       已加载周文件 = ${JSON.stringify(occLoaded2)}`);
  check("第二周按需加载", occLoaded2.length, 2);

  // 回到默认周再校验一次缓存不重复请求
  const before = occLoaded2.length;
  await ev(`(()=>{const s=document.getElementById('week');s.value='14';s.dispatchEvent(new Event('change'));})()`);
  await sleep(700);
  const after = (await ev(`
    performance.getEntriesByType('resource').filter(r => r.name.includes('/occ/')).length
  `));
  check("已加载的周不重复请求", after, before);

  // 今天
  await ev(`document.getElementById('today-btn').click()`);
  await sleep(700);
  const todayWeek = await ev(`document.getElementById('week').value`);
  const todayToast = await ev(`document.getElementById('toast')?.textContent || ''`);
  console.log(`       今天定位 -> 第 ${todayWeek} 周, toast="${todayToast}"`);
  check("今天定位成功", todayToast.includes("已定位"), true);

  // 网格视图
  await ev(`document.querySelector('.tab[data-view="grid"]').click()`);
  await sleep(900);
  check("网格表格存在", await ev(`!!document.querySelector('table.grid')`), true);
  const busyCells = await ev(`document.querySelectorAll('td.busy').length`);
  console.log(`       网格占用格 ${busyCells} 个`);
  check("网格有占用格", busyCells > 0, true);

  const cellTitles = await ev(
    `[...document.querySelectorAll('td.busy')].map(e => e.title).filter(Boolean).slice(0, 4)`, true);
  console.log(`       占用格 title = ${JSON.stringify(cellTitles)}`);
  check("课程名保留", cellTitles.every((t) => t.length > 0), true);
  check("教师已脱敏", cellTitles.every((t) => t.includes("**")), true);

  // 抽屉
  await ev(`document.querySelector('td.room-col')?.click()`);
  await sleep(500);
  check("抽屉打开", await ev(`getComputedStyle(document.getElementById('drawer')).display`), "flex");
  check("详情表格渲染", await ev(`!!document.querySelector('.week-table')`), true);
  await ev(`document.getElementById('drawer-close').click()`);
  await sleep(250);
  check("抽屉关闭", await ev(`getComputedStyle(document.getElementById('drawer')).display`), "none");

  // 主题
  const t0 = await ev(`document.documentElement.dataset.theme`);
  await ev(`document.getElementById('theme-toggle').click()`);
  await sleep(300);
  check("主题切换", (await ev(`document.documentElement.dataset.theme`)) !== t0, true);

  // 强制深色，等样式重算后再扫（同一 tick 内设置+读取会读到旧值）
  await ev(`document.documentElement.dataset.theme = 'dark'`);
  await sleep(400);
  const themeNow = await ev(`document.documentElement.dataset.theme`);
  const panelVar = await ev(`getComputedStyle(document.documentElement).getPropertyValue('--panel').trim()`);
  console.log(`       当前 theme=${themeNow}, --panel=${panelVar}`);
  const whiteBg = await ev(`
    (() => {
      const bad = [];
      for (const el of document.querySelectorAll('body *')) {
        const cs = getComputedStyle(el);
        if (cs.display === 'none') continue;
        if (cs.backgroundColor === 'rgb(255, 255, 255)') bad.push(el.className || el.tagName);
      }
      return [...new Set(bad)].slice(0, 12);
    })()
  `, true);
  console.log(`       深色下白底元素: ${whiteBg.length ? JSON.stringify(whiteBg) : "无"}`);
  check("深色无残留白底", whiteBg.length, 0);

  // 移动端
  await send("Emulation.setDeviceMetricsOverride", { width: 375, height: 812, deviceScaleFactor: 2, mobile: true });
  await sleep(600);
  const noOverflow = await ev(`document.documentElement.scrollWidth <= window.innerWidth + 1`);
  const gridCols = await ev(`getComputedStyle(document.querySelector('.feature-grid')).gridTemplateColumns`);
  console.log(`       375px: 无横向溢出=${noOverflow}, 特性卡列=${gridCols}`);
  check("移动端无横向溢出", noOverflow, true);
  check("特性卡单列", /^\d+(\.\d+)?px$/.test(gridCols), true);

  const failed = results.filter((r) => !r.ok);
  console.log(`\n结果：${results.length - failed.length}/${results.length} 通过`);
  ws.close();
  await fetch(`${CDP}/json/close/${target.id}`);
  process.exit(failed.length ? 1 : 0);
}

main().catch((e) => { console.error("脚本出错:", e.message); process.exit(2); });

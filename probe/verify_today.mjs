/**
 * 验证「今天」按钮、深色模式、移动端布局。
 * 用法：node probe/verify_today.mjs
 * 前置：chrome --headless=new --remote-debugging-port=9223 about:blank
 */
const CDP = "http://127.0.0.1:9223";
const PAGE = "http://127.0.0.1:8770/";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const target = await (await fetch(`${CDP}/json/new?${encodeURIComponent(PAGE)}`, { method: "PUT" })).json();
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  let seq = 0;
  const pending = new Map();
  ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  });
  await new Promise((r) => ws.addEventListener("open", r, { once: true }));

  const send = (method, params = {}) =>
    new Promise((resolve) => {
      const id = ++seq;
      pending.set(id, resolve);
      ws.send(JSON.stringify({ id, method, params }));
    });

  const ev = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (r.result?.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails).slice(0, 300));
    return r.result?.result?.value;
  };

  await send("Page.enable");
  await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", {
    width: 1440, height: 900, deviceScaleFactor: 1, mobile: false,
  });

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

  // ---- 今天按钮 ----
  const pill = await ev(`document.querySelector('.today-pill')?.textContent.replace(/\\s+/g,' ').trim()`);
  check("顶栏显示今天周次", pill, "今天 第 14 周 周一");

  await ev(`document.getElementById('today-btn').click()`);
  await sleep(1400);
  check("点击后 week", await ev(`document.getElementById('week').value`), "14");
  check("点击后 weekday", await ev(`document.getElementById('weekday').value`), "1");
  check("URL 已同步 week", await ev(`new URLSearchParams(location.search).get('week')`), "14");

  const toastText = await ev(`document.getElementById('toast')?.textContent || ''`);
  check("出现提示", toastText.includes("第 14 周"), true);

  const cards = await ev(`document.querySelectorAll('.room').length`);
  console.log(`       第14周周一 空闲教室 ${cards} 间`);
  check("有空闲教室", cards > 0, true);

  // ---- 深色模式 ----
  const theme0 = await ev(`document.documentElement.dataset.theme`);
  const bg0 = await ev(`getComputedStyle(document.body).backgroundColor`);
  await ev(`document.getElementById('theme-toggle').click()`);
  await sleep(400);
  const theme1 = await ev(`document.documentElement.dataset.theme`);
  const bg1 = await ev(`getComputedStyle(document.body).backgroundColor`);
  check("主题发生切换", theme0 !== theme1, true);
  check("背景色随主题变化", bg0 !== bg1, true);
  console.log(`       ${theme0}(${bg0}) -> ${theme1}(${bg1})`);
  check("主题写入 localStorage", await ev(`localStorage.getItem('roomlens-theme')`), theme1);

  const darkPanel = await ev(`getComputedStyle(document.querySelector('.topbar')).backgroundColor`);
  console.log(`       顶栏背景 = ${darkPanel}`);

  // ---- 刷新后保持主题 ----
  await ev(`location.reload()`);
  await sleep(2500);
  check("刷新后保持主题", await ev(`document.documentElement.dataset.theme`), theme1);

  // ---- 移动端 ----
  await send("Emulation.setDeviceMetricsOverride", {
    width: 375, height: 812, deviceScaleFactor: 2, mobile: true,
  });
  await sleep(600);
  const cols = await ev(`getComputedStyle(document.getElementById('result')).gridTemplateColumns`);
  const topbarDir = await ev(`getComputedStyle(document.querySelector('.topbar')).flexDirection`);
  const overflowX = await ev(`document.documentElement.scrollWidth <= window.innerWidth + 1`);
  const btnH = await ev(`document.getElementById('today-btn').getBoundingClientRect().height`);
  console.log(`       375px 下: 卡片列=${cols}, topbar=${topbarDir}, 无横向溢出=${overflowX}, 按钮高=${btnH}px`);
  check("移动端无横向溢出", overflowX, true);
  check("顶栏改纵向堆叠", topbarDir, "column");
  check("卡片变单/双列", /^\d+(\.\d+)?px(\s+\d+(\.\d+)?px)?$/.test(cols), true);
  check("按钮触控高度足够", btnH >= 36, true);

  // 抽屉在移动端应铺满
  await ev(`document.querySelector('.room')?.click()`);
  await sleep(900);
  const drawerW = await ev(`document.getElementById('drawer').getBoundingClientRect().width`);
  const panelW = await ev(`document.querySelector('.drawer-panel').getBoundingClientRect().width`);
  console.log(`       抽屉 ${drawerW}px / 面板 ${panelW}px`);
  check("抽屉面板铺满手机宽度", Math.abs(panelW - 375) < 2, true);

  const failed = results.filter((r) => !r.ok);
  console.log(`\n结果：${results.length - failed.length}/${results.length} 通过`);
  ws.close();
  await fetch(`${CDP}/json/close/${target.id}`);
  process.exit(failed.length ? 1 : 0);
}

main().catch((e) => { console.error("脚本出错:", e.message); process.exit(2); });

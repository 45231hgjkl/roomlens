/**
 * 深色模式下扫描残留的纯白背景 / 纯黑文字。
 * 用法：node probe/verify_theme_colors.mjs
 */
const CDP = "http://127.0.0.1:9223";
const PAGE = "http://127.0.0.1:8770/?week=14&weekday=1&periods=1,2";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const target = await (await fetch(`${CDP}/json/new?${encodeURIComponent(PAGE)}`, { method: "PUT" })).json();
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
    if (r.result?.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails).slice(0, 200));
    return r.result?.result?.value;
  };

  await send("Page.enable");
  await send("Runtime.enable");
  for (let i = 0; i < 60; i++) {
    if ((await ev(`document.querySelectorAll('.room').length`)) > 0) break;
    await sleep(250);
  }

  // 强制深色
  await ev(`document.documentElement.dataset.theme='dark'`);
  await sleep(400);

  const scan = await ev(`
    (() => {
      const bad = [];
      for (const el of document.querySelectorAll('body *')) {
        const cs = getComputedStyle(el);
        if (cs.display === 'none' || cs.visibility === 'hidden') continue;
        const bg = cs.backgroundColor;
        if (bg === 'rgb(255, 255, 255)' || bg === 'rgb(250, 250, 250)') {
          bad.push((el.id ? '#' + el.id : el.tagName.toLowerCase() + '.' + (el.className || '').toString().split(' ')[0]));
        }
      }
      return [...new Set(bad)].slice(0, 25);
    })()
  `, true);

  console.log("深色下仍是白底的元素：", scan.length ? scan : "无");

  // 打开抽屉再扫一次
  await ev(`document.querySelector('.room')?.click()`);
  await sleep(900);
  const scan2 = await ev(`
    (() => {
      const bad = [];
      for (const el of document.querySelectorAll('.drawer-panel *')) {
        const cs = getComputedStyle(el);
        if (cs.display === 'none') continue;
        const bg = cs.backgroundColor;
        if (bg === 'rgb(255, 255, 255)') bad.push(el.tagName.toLowerCase() + '.' + (el.className || '').toString().split(' ')[0]);
      }
      return [...new Set(bad)].slice(0, 15);
    })()
  `);
  console.log("抽屉内仍是白底：", scan2.length ? scan2 : "无");

  // 正文对比度
  const colors = await ev(`
    (() => {
      const b = getComputedStyle(document.body);
      const r = document.querySelector('.room');
      const rs = r ? getComputedStyle(r) : null;
      return {
        bodyBg: b.backgroundColor, bodyFg: b.color,
        roomBg: rs?.backgroundColor, roomFg: rs?.color,
        topbarBg: getComputedStyle(document.querySelector('.topbar')).backgroundColor,
        tableHead: getComputedStyle(document.querySelector('th') || document.body).backgroundColor
      };
    })()
  `);
  console.log("关键配色：", JSON.stringify(colors, null, 2));

  const ok = scan.length === 0 && scan2.length === 0;
  console.log(ok ? "\nPASS  深色下无残留白底" : "\nFAIL  有元素没跟随主题");
  ws.close();
  await fetch(`${CDP}/json/close/${target.id}`);
  process.exit(ok ? 0 : 1);
}

main().catch((e) => { console.error("出错:", e.message); process.exit(2); });

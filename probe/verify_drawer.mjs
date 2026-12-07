/**
 * 用 CDP 实测抽屉的开关：初始隐藏 -> 点教室打开 -> 点 ✕ 关闭。
 * 用法：node probe/verify_drawer.mjs
 * 前置：chrome --headless=new --remote-debugging-port=9223 about:blank
 */
const CDP = "http://127.0.0.1:9223";
const PAGE = "http://127.0.0.1:8770/?week=8&weekday=4&periods=1,2";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const resp = await fetch(`${CDP}/json/new?${encodeURIComponent(PAGE)}`, { method: "PUT" });
  const target = await resp.json();
  const ws = new WebSocket(target.webSocketDebuggerUrl);

  let seq = 0;
  const pending = new Map();
  ws.addEventListener("message", (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      pending.get(msg.id)(msg);
      pending.delete(msg.id);
    }
  });
  await new Promise((r) => ws.addEventListener("open", r, { once: true }));

  const send = (method, params = {}) =>
    new Promise((resolve) => {
      const id = ++seq;
      pending.set(id, resolve);
      ws.send(JSON.stringify({ id, method, params }));
    });

  const evaluate = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (r.result?.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails));
    return r.result?.result?.value;
  };

  await send("Page.enable");
  await send("Runtime.enable");
  for (let i = 0; i < 40; i++) {
    const cards = await evaluate(`document.querySelectorAll('.room').length`);
    if (cards > 0) break;
    await sleep(250);
  }

  const results = [];
  const check = (label, actual, expected) => {
    const ok = actual === expected;
    results.push({ label, actual, expected, ok });
    console.log(`${ok ? "PASS" : "FAIL"}  ${label}  actual=${JSON.stringify(actual)}`);
  };

  const display = () => evaluate(`getComputedStyle(document.getElementById('drawer')).display`);
  const hiddenAttr = () => evaluate(`document.getElementById('drawer').hasAttribute('hidden')`);

  check("初始 display", await display(), "none");
  check("初始 hidden 属性", await hiddenAttr(), true);

  const cards = await evaluate(`document.querySelectorAll('.room').length`);
  console.log(`       页面空闲教室卡片数 = ${cards}`);

  await evaluate(`document.querySelector('.room').click()`);
  await sleep(900);
  check("点教室后 display", await display(), "flex");
  check("点教室后 hidden 属性", await hiddenAttr(), false);
  const title = await evaluate(`document.getElementById('drawer-title').textContent`);
  console.log(`       抽屉标题 = ${title}`);
  const hasWeekTable = await evaluate(`!!document.querySelector('.week-table')`);
  check("详情表格已渲染", hasWeekTable, true);

  await evaluate(`document.getElementById('drawer-close').click()`);
  await sleep(300);
  check("点 ✕ 后 display", await display(), "none");
  check("点 ✕ 后 hidden 属性", await hiddenAttr(), true);

  await evaluate(`document.querySelector('.room').click()`);
  await sleep(700);
  await evaluate(`document.getElementById('drawer').click()`);
  await sleep(300);
  check("点遮罩后 display", await display(), "none");

  await evaluate(`document.querySelector('.room').click()`);
  await sleep(700);
  await evaluate(
    `document.getElementById('drawer').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));`
  );
  await evaluate(`document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))`);
  await sleep(300);
  check("按 ESC 后 display", await display(), "none");

  const failed = results.filter((r) => !r.ok);
  console.log(`\n结果：${results.length - failed.length}/${results.length} 通过`);
  ws.close();
  await fetch(`${CDP}/json/close/${target.id}`);
  process.exit(failed.length ? 1 : 0);
}

main().catch((e) => {
  console.error("验证脚本出错:", e.message);
  process.exit(2);
});

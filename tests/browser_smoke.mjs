// Offline UI check using the same desktop Playwright installation as tools/login.mjs.
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtemp, rm } from "node:fs/promises";
import { createRequire } from "node:module";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const { chromium } = createRequire(path.resolve(process.argv[2], "web/package.json"))("playwright");
const python = path.resolve(process.argv[3]);
const socket = createServer();
socket.listen(0, "127.0.0.1");
await once(socket, "listening");
const port = socket.address().port;
await new Promise(resolve => socket.close(resolve));
const directory = await mkdtemp(path.join(tmpdir(), "pulse-ui-test-"));
const password = randomBytes(24).toString("hex");
const server = spawn(python, ["-m","tests.fixture_server",String(port)], {
  cwd:root,env:{...process.env,DATA_DIR:directory,ADMIN_PASSWORD:password,FIRST_HOURS:"2"},windowsHide:true,stdio:["pipe","ignore","ignore"]
});
const exit = once(server, "exit");
const url = "http://127.0.0.1:" + port;
let browser;
try {
  let ready = false;
  for (let i=0; i<100 && !ready; i++) {
    try { ready = (await fetch(url+"/healthz")).ok; } catch { await sleep(100); }
  }
  assert.ok(ready);
  browser = await chromium.launch({headless:true,...(process.argv.includes("--chrome")?{channel:"chrome"}:{})});
  const page = await browser.newPage({httpCredentials:{username:"admin",password}, viewport:{width:390,height:844}});
  const errors = [];
  page.on("pageerror", error => errors.push(error.name));
  if (process.argv.includes("--debug")) {
    page.on("response", r=>console.log(new URL(r.url()).pathname, r.status(), r.headers()["content-type"]));
    page.on("console", m=>console.log(m.type(), m.text()));
    page.on("pageerror", e=>console.log(e.message));
  }
  await page.goto(url);
  await page.getByText("等待导入本人会话",{exact:true}).waitFor();
  await page.getByRole("button",{name:"暂停自动采集"}).click();
  await page.getByRole("button",{name:"恢复自动采集"}).waitFor();
  await page.getByRole("button",{name:"30 分钟",exact:true}).click();
  await page.getByRole("button",{name:"保存",exact:true}).click();
  await page.getByText("当前间隔 1800 秒",{exact:true}).waitFor();
  const session = {uid:"fixture",accessToken:"fictional-at",refreshToken:"fictional-rt",accessTokenExpireTime:Date.now()+3600000};
  await page.locator("#session").setInputFiles({name:"fictional-session.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(session))});
  await page.getByRole("button",{name:"导入会话"}).click();
  await page.getByText("本地已保存账号会话",{exact:true}).waitFor();
  await page.getByRole("button",{name:"立即同步"}).click();
  await page.getByRole("cell",{name:"74 bpm",exact:true}).waitFor();
  assert.equal(await page.locator("#samples tr").count(),1);
  assert.ok(await page.locator("#heart").evaluate(img=>img.complete && img.naturalWidth>0));
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.setViewportSize({width:1280,height:850});
  await page.reload();
  await page.getByText("当前间隔 1800 秒",{exact:true}).waitFor();
  assert.deepEqual(errors,[]);
  console.log("PASS: private page, mobile layout, settings, pause, session import, manual sync and SVG");
} finally {
  if (browser) await browser.close();
  server.stdin.end();
  await exit;
  await rm(directory,{recursive:true,force:true,maxRetries:5,retryDelay:100});
}


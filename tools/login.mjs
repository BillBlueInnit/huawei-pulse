// One-time desktop login. The pinned external helper stays in its own checkout.
import { createHash } from "node:crypto";
import { mkdtemp, readFile, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { setTimeout as sleep } from "node:timers/promises";

const digest = "8b4ade8786a74e9c8c15f6776ad5508ca1c6f7a6bbea6f5e8e87b6796e60f1e9";
async function main() {
  if (!process.argv[2]) throw Error("usage");
  const root = path.resolve(process.argv[2]);
  const code = (await readFile(path.join(root, "skill/scripts/browser_step.js"), "utf8")).replaceAll("\r\n", "\n");
  if (createHash("sha256").update(code).digest("hex") !== digest) throw Error("source");
  const { default: step } = await import("data:text/javascript;base64," + Buffer.from("export default " + code).toString("base64"));
  if (process.argv.includes("--check-source")) { console.log("已核对登录辅助程序。"); return; }
  const { chromium } = createRequire(path.join(root,"web/package.json"))("playwright");
  const checkOnly = process.argv.includes("--check-browser");
  const browser = await chromium.launch({headless:checkOnly,
    ...(process.argv.includes("--chrome") ? {channel:"chrome"} : {})});
  try {
    const page = await browser.newPage();
    if (checkOnly) {
      console.log("一次性浏览器已就绪。");
      return;
    }
    page.setDefaultTimeout(12000);
    async function act(action) { page.__huaweiHealthInput = {action}; return step(page); }
    await act("start");
    console.log("请在华为官方窗口完成本人登录及验证。等待时间为十分钟。");
    const deadline = Date.now() + 600000;
    while (Date.now() < deadline && !page.isClosed()) {
      const state = await act("status");
      if (state.error) throw Error("authorization");
      if (state.authorizationCodeReady) {
        if (!(await act("exchange")).sessionReady) throw Error("exchange");
        const session = await act("session");
        const dir = await mkdtemp(path.join(homedir(), ".huawei-pulse-login-"));
        const target = path.join(dir, "session.json");
        await writeFile(target, JSON.stringify(session), {mode:0o600,flag:"wx"});
        console.log("请在 SSH 隧道中的管理页面导入此文件，随后删除本机副本：", target);
        return;
      }
      await sleep(800);
    }
    throw Error("timeout");
  } finally { await browser.close(); }
}
main().catch(() => {
  console.error("登录辅助程序未完成。请核对参考提交、Playwright 浏览器安装和官方验证窗口；不会自动重试。");
  process.exitCode = 1;
});


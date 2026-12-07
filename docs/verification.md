# 验证记录

2026-12-07，在 Windows、CPython 3.14.6 的独立虚拟环境中使用锁定依赖完成下列验证。所有模拟测量、标识和令牌均为虚构值。验证期间没有登录华为、申请短信或读取任何真实健康记录。

| 检查 | 实际结果 |
| --- | --- |
| `python -m unittest discover -s tests -v` | 14 项通过。覆盖点与容器解析、UTC 毫秒与展示时区、重复/迟到/修正、过时修订、空结果、partial 保存、上游错误、429 阶梯与 Retry-After、冷却持久化、分页/整轮限时、会话失效、查询与续期互斥、禁止第二实例、设置验证、间隔修改唤醒、断线补查和只读页面的请求数。 |
| `python tests/restart_smoke.py` | 真实 Uvicorn 和回环 HTTP。进程替换前后，虚构会话、心率、设置、暂停状态、最近结果和运行历史一致，替换后再次同步通过。 |
| `node tests/browser_smoke.mjs <参考目录> <项目虚拟环境的Python路径> --chrome` | Chrome 完成首次打开私有页面、暂停、选择并保存 30 分钟、上传虚构会话、手动同步和显示最近测量/SVG。390 px 宽页面无横向溢出，1280 px 宽刷新后设置仍在。 |
| 登录 helper 离线检查 | 上游固定提交及浏览器脚本 SHA-256 已核对。使用上游 package-lock 安装 Playwright 1.65.2，`--check-browser --chrome` 成功打开并关闭隔离的空白页。 |
| 依赖与部署检查 | SHA-256 锁定依赖实际安装通过。Linux x86_64 / Python 3.14 依赖解析通过 dry-run。已查询 Docker 官方镜像清单并固定多架构摘要。Docker Compose v2.39.4 成功解析配置，确认只读根文件系统、回环端口和命名卷挂载。 |

## 仍需执行

- 当前 Windows 主机没有 Docker 引擎或可用 WSL 发行版，未在此处构建或启动 Debian 容器。已提供 `python3 tests/restart_smoke.py --docker`，会通过真实 Compose 容器重建验证持久卷。仓库中的 GitHub Actions 工作流也包含这项检查，本次未向远程仓库推送或触发工作流。
- 未接触本人的账号、设备或 Debian 服务器。需按 README 验证图形/设备验证流程、区域验证、实际点值与 App 对时、来源、连续轮询、真实限流表现、续期和重启。真实接口返回的额外字段、截断语义和刷新令牌寿命仍未知。


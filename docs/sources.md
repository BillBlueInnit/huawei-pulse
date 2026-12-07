# 数据来源、参考版本与许可

本项目读取本人华为账号中已同步至中国大陆区运动健康云的点数据。该通道是非官方 App 云端接口，稳定性、令牌寿命、特定账号可见字段和手表上传延迟均没有服务保证。公开的第三方 Health Service Kit 授权体系与这里的 App 会话不同。

| 参考项目 | 本次核对的提交 | 使用范围 |
| --- | --- | --- |
| Jocs/iHealth | `d35ddb2694e645e782be218c82b263d4f9f05e4a` | README 动态心形和最近心率的展示思路。该提交 LICENSE 为 MIT，未发现 AGENTS.md。huawei-pulse 自行绘制 SVG、自行生成页面。 |
| Ithrael/huawei-health-cloud-export | `2c1edfa09aef7b0f3ead8c1a4442aec917ca4119` | 本人中国大陆区会话格式、三个云端请求的协议事实、点类型与测量时间依据。该提交有根 AGENTS.md，未发现显式 LICENSE/COPYING。采集与调度独立实现；上游登录辅助代码由使用者从固定提交另外取得，未打包进源码或镜像。 |

[iHealth 固定版本](https://github.com/Jocs/iHealth/tree/d35ddb2694e645e782be218c82b263d4f9f05e4a) · [该提交 MIT 文件](https://github.com/Jocs/iHealth/blob/d35ddb2694e645e782be218c82b263d4f9f05e4a/LICENSE) · [华为云导出参考版本](https://github.com/Ithrael/huawei-health-cloud-export/tree/2c1edfa09aef7b0f3ead8c1a4442aec917ca4119)

### 核对记录

- `web/README.md`、`web/service.py` 和 `web/Dockerfile`：参考服务提供单账号本地登录、查询和浏览器运行环境。其 Python 进程用 session_lock 协调查询和续期。独立 CLI 和 keepalive 并不共享 Web 进程的这把锁。[Web 实现](https://github.com/Ithrael/huawei-health-cloud-export/blob/2c1edfa09aef7b0f3ead8c1a4442aec917ca4119/web/service.py)
- `skill/scripts/health.py` 与 `keepalive.py`：本人会话字段、正常刷新、账号区域验证来自这两个实现。keepalive 有自己的文件锁。未发现能证明本用户刷新令牌有效期的证据。[会话协议](https://github.com/Ithrael/huawei-health-cloud-export/blob/2c1edfa09aef7b0f3ead8c1a4442aec917ca4119/skill/scripts/health.py)
- `skill/scripts/export.py`：选择类型 7 后仍读取运动、轨迹和多个汇总/报告。days=1 的起点为中国时区当天零时。按 version 读取时使用同步目标和本轮分页上限，未体现可直接跨轮复用的持久化游标。[导出计划](https://github.com/Ithrael/huawei-health-cloud-export/blob/2c1edfa09aef7b0f3ead8c1a4442aec917ca4119/skill/scripts/export.py)
- `skill/references/interfaces.md` 和 `api-catalog.json`：记录了基于 Android 运动健康 17.0.10.300 的接口来源、部分账号实测和按毫秒时间窗口读 type 7 的路径。`type-mapping.json` 为新版类型字典；核心类型 7 在 export.py 的 CORE 补充表中。结合 mapping.json、dashboard.py 及上游虚构测试区分动态与静息键。上游的实测记录不能证明本用户手表已接通。[接口清单](https://github.com/Ithrael/huawei-health-cloud-export/blob/2c1edfa09aef7b0f3ead8c1a4442aec917ca4119/skill/references/interfaces.md) · [字段映射](https://github.com/Ithrael/huawei-health-cloud-export/blob/2c1edfa09aef7b0f3ead8c1a4442aec917ca4119/skill/references/mapping.json)
- 核对上游根 AGENTS.md、README.md、skill/SKILL.md 和浏览器流程。登录由用户在官方页面亲自操作；辅助脚本校验 OAuth state，仅凭本人授权码换取会话。固定浏览器脚本在统一 LF 后的 SHA-256 为 `8b4ade8786a74e9c8c15f6776ad5508ca1c6f7a6bbea6f5e8e87b6796e60f1e9`。启动器校验该摘要后加载，不使用第三方服务私钥或秘密凭据。[浏览器 helper](https://github.com/Ithrael/huawei-health-cloud-export/blob/2c1edfa09aef7b0f3ead8c1a4442aec917ca4119/skill/scripts/browser_step.js)

huawei-pulse 原创代码和文档使用 [MIT License](../LICENSE)。外部依赖和单独获取的上游文件沿用其各自许可条件。


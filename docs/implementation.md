# 配置和运行约定

## 查询与会话

生产进程只向两个固定的 HTTPS 域名发起请求，复用一个 HTTPX AsyncClient，检查 TLS 证书，禁止跳转和环境代理。每轮先读取同一数据库内的会话。访问令牌在 120 秒内到期时先向 `healthsession.things.dbankcloud.cn` 请求 `/commonAbility/userAccessToken/refresh`，核对 UID 和新到期时间，并事务保存返回的轮换令牌。每轮再用 `/commonAbility/userAccessToken/query` 核对 UID、siteId 1 和 CN。台账分别记录成功续期次数与上次身份确认时间。续期按查询需求进行，暂停期间、服务停机期间没有独立 keepalive。

健康读取固定为 `healthdata.dbankcloud.cn/dataQuery/health/getHealthData`，参数为 `type=7, queryType=2, dataType=2, deviceCode=0` 加滚动 Unix 毫秒起止。该响应模型公开参考中包含 `detailInfos` 列表和按键分组的 `data` 列表。服务器只读取心率点数据。无全量导出、运动、轨迹、报告或日汇总请求。

首轮取之前 24 小时，平时取之前 2 小时。距最近一次成功宽窗口达到 86400 秒时取之前 48 小时。距完整成功查询已超过常规回查窗口、已有成功记录后重新导入会话或上轮中断时，也安排一次宽窗口。更短的断线由常规重叠窗口覆盖。窗口都以本轮开始时刻为右界，左端加 1 毫秒，按最多 6 小时拆成互不重叠的闭区间。完整成功时间仅在查询、解析及落库均成功后推进。如果所有分段都已读取并落库，且唯一问题为部分字段暂不支持，同时读到了有效点，则下一轮使用常规短窗口。该轮仍记为部分更新，每日宽窗口继续回查。48 小时之外才上传的旧记录可能漏收。

按时段接口目前没有确认的续页协议。每轮最多 `MAX_PARTS` 个分段，有剩余区间、超时、超大响应或观察到未消费的续页提示时标记未完成。没有尝试猜测下一页，也没有跨轮 version 游标。对于上游无提示的截断，无法单从 HTTP 200 证明云端全部历史已返回。“成功”表示本轮计划区间处理完成。

默认常规轮次通常是 1 次身份查询 + 1 次心率读取，首次 24 小时通常为 1 + 4，48 小时通常为 1 + 8。续期及重试另计。每天 96 个理想调度周期与 HTTP 请求数是两个指标。调度以轮次结束为基准，实际次数也受耗时、暂停和退避影响。

## 单实例调度

FastAPI lifespan 启动一个 asyncio 任务，退出时唤醒并等待它结束。应用持有数据目录的生命周期排他锁（Debian 为 flock）。锁竞争会使第二个实例启动失败。同一账号使用单目录、单副本、一个 Uvicorn worker；不同卷之间没有共享锁。单个进程内的互斥锁覆盖整个查询、按需刷新、令牌写回或文件导入；手动请求遇忙返回 409。更新设置时仅唤醒当前循环，正在执行的轮次继续。运行期间改间隔时，基于该轮结束时间计算下一次。

自动运行到期时间为 `max(上轮结束 + 当前间隔, 冷却截止)`。首次导入且自动采集启用时直接到期。设置更新或重启后即使错过多个周期，最多先执行一轮。手动同步可提前并可在暂停时运行，仍受互斥、授权和冷却限制。运行中或自动调度关闭时状态接口的下次自动尝试为 null。

## 错误与更新

| 状态 | 行为 |
| --- | --- |
| ok / unchanged / empty | 分别表示有变化、窗口中样本已存在、或识别出的列表为空；保留历史。 |
| rate_limited | HTTP 429 或数值 resultCode 429；解析 Retry-After 的秒数或 HTTP 日期，否则使用递增档位。重启、手动同步和再次导入均遵守既有冷却。 |
| network | 超时、连接错误、HTTP 5xx。幂等读取最多追加 1 次短延迟重试；有 Retry-After 就直接结束本轮并遵守。在后续轮次使用 60 秒起、最多 3600 秒的分档退避及正常间隔的较晚者。刷新请求单轮最多一次。 |
| reauth | HTTP 401、明确的 invalid_token / invalid_grant，或续期后到期时间仍过近。停止自动与手动查询，等待正常重新授权。 |
| account_mismatch / access_denied | UID、区域不符或 HTTP 403。停止请求，核对授权。 |
| unsupported_fields / parse_error | 遇到不支持的容器、只有静息/汇总值、缺失可靠时间、畸形 JSON 或不合法数值。日志保留原因，不写零值。 |
| incomplete / partial | 已读分段或响应中的有效点可入库。分段未读完、返回部分覆盖标志或部分点无效时，成功时间和宽窗口标记不推进。末段遇 429/5xx 时保留前段样本，整轮显示具体故障。 |
| upstream_error | 其他响应或未识别的业务码，保守标记失败；自定义华为业务码与令牌失效的完整映射仍需实测。 |
| interrupted / local_error | 上轮未正常结束或应用处理失败。未提交的 SQLite 事务会回滚。 |

HTTP 单次连接限时 8 秒、每次读写限时 15 秒，另有整轮超时。每个解码后的响应最多 8 MiB。应用日志不包含原始请求体、令牌、密码、验证码或完整敏感响应。排障时优先查看管理页的最近采集日志。

## 样本身份与时间

- UTC 记录测量时刻为 Unix 毫秒，取点的 `startTime`。缺少点时间时，单动态点允许使用外层开始时间，条件为结束时间缺失或与开始相同。区间中多个无时标值、仅有日期、秒/微秒、modifiedTime 或请求时间均不能替代测量时间。
- 只解析动态键 `DATA_POINT_DYNAMIC_HEARTRATE` / `2002` 的整数 bpm（1–255，项目输入保护）。支持数字、JSON 数字字符串及含整型 `heartRate` 的对象。静息键、日最高、日最低、日均值不进入最近列表。设备代码和来源枚举按上游原值保存。
- 身份键在本账号卷内由动态心率类型、来源字段、设备代码和原始 `dataId` / `recordId` 构成。点自身的 ID 优先；父级 ID 下可能有多个具备时间的子点时追加测量毫秒。无 ID 时用来源、设备、类型和测量毫秒。bpm 不进入身份键，以便修正已有记录；没有来源的同一毫秒内不同设备的记录无法可靠拆分。
- 已有样本保留首次获取时间，并在修正时更新；双方都有有效 modifiedTime 时忽略较旧版本。缺少修订时间时使用最近读取的有效值。ID 和来源均改变、或无 ID 记录的时间被改动时，无法证明与旧记录相同。当前不推断上游删除标记的语义。
- SQLite 记录 unit、quality、窗口覆盖状态、来源、设备、原始 ID、first_seen、updated。每轮样本、计数、结果与成功时间在同一事务提交；轮换后的会话单独及时提交。展示按测量时间及稳定键排序，仅取最近五条。UTC 转换在展示时完成。
- SVG 根据最近样本、显示设置和共享状态渲染，内容相同时保持现有文件，有变化时同目录临时文件原子替换。图片不包含设备、UID、原始 ID 或操作日志。

## 环境设置

| .env 项 | 默认值 | 含义 |
| --- | --- | --- |
| ADMIN_PASSWORD | 必填 | 至少 24 个可打印 ASCII 字符。建议 32 字节随机值。 |
| HOST_PORT | 8080 | Debian 回环监听端口。 |
| POLL_INTERVAL_SECONDS | 900 | 60–86400，只用于初始化 SQLite；日后以网页和接口保存的值为准。 |
| DISPLAY_TIMEZONE | Asia/Shanghai | IANA 时区，影响网页和 SVG。 |
| PUBLIC_SVG / SVG_SHOW_TIME | 0 / 0 | PUBLIC_SVG=1 允许匿名读取图片。SVG_SHOW_TIME=1 为不带主题参数的图片开启测量时间与状态。 |
| FIRST_HOURS / NORMAL_HOURS / RECOVERY_HOURS | 24 / 2 / 48 | 各 1–168 小时。补查覆盖应至少与常规窗口一样长。 |
| MAX_PARTS | 32 | 每轮最多 1–64 个 6 小时分段。 |
| ROUND_TIMEOUT_SECONDS | 90 | 5–600 秒，整轮上游操作期限。 |
| RATE_BACKOFF_SECONDS | 1800,3600,7200 | 连续限流档位，耗尽后继续取最后一档；每档 1–604800 秒。 |
| DATA_DIR | 容器固定 /var/lib/huawei-pulse | 直接运行 Python 时默认相对路径 data。 |

`.env` 的部署选项变更后执行 `docker compose up -d`。SQLite 设置即时生效。服务使用私有的本地数据库文件，样本和运行履历默认保留，管理页展示最近 30 轮。当前无自动保留期限。

## HTTP 接口

除本地健康检查及显式公开的 SVG 外均需 HTTP Basic 管理鉴权。所有修改请求附带 `X-Pulse-Action: 1`；该自定义头配合同源限制，阻止第三方页面直接提交管理表单。请通过 SSH 隧道或私有 HTTPS 使用管理接口。

| 方法与路径 | 请求 / 返回 |
| --- | --- |
| GET / | 私有管理页。 |
| GET /healthz | 本地调度任务存活时 200；已终止返回 503。无华为请求。 |
| GET /heart.svg | 最近一次有效测量的图片，默认需鉴权。可选 `?theme=light` 或 `?theme=dark`，两种样式均显示心率、单位和样本的服务端更新时间（updated），按 DISPLAY_TIMEZONE 格式化到分钟。 |
| GET /api/status | 当前状态、设置、会话保存与验证时间、近五条样本和近 30 轮履历。 |
| GET /api/settings | poll_interval_seconds 和 paused。 |
| PATCH /api/settings | JSON，可以只提供整数 poll_interval_seconds 或布尔 paused。非法值 422。 |
| POST /api/sync | 无请求体；等待本轮完成，返回 status。200 表示轮次结束，需读取 status 判断采集结果。并发 / 缺少授权返回 409，冷却返回 429 及 Retry-After。 |
| POST /api/session | application/json，最大 64 KiB。请求体为本人私有会话；原子替换同一 UID 的凭据，返回 session_saved。身份验证在采集时进行。 |

状态字段 attempted_at、succeeded_at、verified_at、next_attempt_at、cooldown_until 和运行起止时间为 UTC Unix **秒**。样本 measured_ms、查询窗口边界和 duration_ms 为**毫秒**。samples[].source 是保留字段名与原始值的 JSON 字符串；空对象表示云端未提供相应来源字段。runs[].requests 是所有上游 HTTP 尝试，包括失败与重试；rows_seen 为返回的原始行数，valid 为窗口内解析出的有效点数，inserted / updated 为落库变化数。

用 curl 在隧道本机交互输入管理密码：

```sh
curl -u admin http://127.0.0.1:18080/api/status
curl -u admin -X PATCH -H 'X-Pulse-Action: 1' -H 'Content-Type: application/json' \
  --data '{"poll_interval_seconds":1800,"paused":false}' http://127.0.0.1:18080/api/settings
curl -u admin -X POST -H 'X-Pulse-Action: 1' http://127.0.0.1:18080/api/sync
```

## 维护代码

`pulse/cloud.py` 封装三个固定上游路由与错误分类；`samples.py` 负责时间、点值和身份；`store.py` 管理事务；`scheduler.py` 负责互斥、时间和调度；`web.py` 提供服务入口。数据库迁移按 `pulse/migrations/001.sql` 起的连续序号运行，版本在 PRAGMA user_version 中记录。扩展类型时应新增适配和虚构测试；现有计划只拉取心率。

依赖锁包括传递依赖及包哈希。维护者更新时在审阅 `requirements.in` 后运行 `uv pip compile requirements.in --python-version 3.14 --universal --generate-hashes -o requirements.txt`，重新执行全部测试。基础镜像锁定 Debian Bookworm 版 Python 多架构镜像摘要，更新摘要时同样重建验证。

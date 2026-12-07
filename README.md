# huawei-pulse

把华为运动健康云中最近一次**有测量时间的动态心率**做成可嵌入 GitHub README 的心形 SVG。私有网页可以查看最近五条测量、上次成功查询、每轮请求数和下次尝试时间。默认每 900 秒查询一次云端。iPhone 和 Android 都继续按平时的方式同步手表。

**验收状态**：已在 Debian 12 x86_64 上完成 Docker 部署，验证了管理页与 SVG 鉴权、容器健康和非 root 运行。14 项离线测试及独立测试卷的容器重建测试均通过。当前待验证的是本人中国大陆账号的首次登录、GT Runner 2 的心率与时间对照，以及真实令牌续期。首次部署显示“等待导入本人会话”，示例数据只进入测试卷。

## 在 Debian 上启动

服务器需要 Docker Engine、Docker Compose v2。复制本项目到服务器的独立目录，进入包含 `compose.yaml` 的目录。源码包可用 `tar -xzf huawei-pulse-source.tar.gz && cd huawei-pulse` 解开。

```sh
# 首次部署。若已有 .env 请保留原文件
umask 077
test -e .env || sed "s/^ADMIN_PASSWORD=$/ADMIN_PASSWORD=$(openssl rand -hex 32)/" .env.example > .env
chmod 600 .env
docker compose config --quiet
docker compose up -d --build
docker compose ps
curl --fail http://127.0.0.1:8080/healthz
```

在服务器私有终端查看 `.env` 中的管理口令并保存到密码管理器。管理用户名为 `admin`。避免把 `docker compose config` 的完整输出或环境内容贴到公开位置。

在自己的电脑上打开 SSH 隧道，将下面的用户名和主机名换为你的服务器：

```sh
ssh -N -L 18080:127.0.0.1:8080 user@debian-host
```

保持隧道开启，在**本机浏览器**打开 [管理页面](http://127.0.0.1:18080/)。HTTP Basic 弹窗填写管理口令。默认端口只绑定 Debian 的回环地址。

## 首次连接与重新授权

以下操作只需在有图形桌面的自己的电脑上执行。无桌面 Debian 不需要 Node.js、Chrome 或图形转发。本地 Windows、macOS 或 Linux 需要 Git、Node.js 20+ 和本项目的 `tools/login.mjs`。在本项目目录用终端执行以下命令，参考仓库保存在相邻目录：

```sh
git clone https://github.com/Ithrael/huawei-health-cloud-export.git ../huawei-login-ref
git -C ../huawei-login-ref checkout --detach 2c1edfa09aef7b0f3ead8c1a4442aec917ca4119
npm ci --prefix ../huawei-login-ref/web
npm exec --prefix ../huawei-login-ref/web -- playwright install chromium
node tools/login.mjs ../huawei-login-ref --check-source
node tools/login.mjs ../huawei-login-ref --check-browser
node tools/login.mjs ../huawei-login-ref
```

若本机已安装 Google Chrome，可以跳过安装 Chromium 的命令，在浏览器检测和登录命令末尾追加 `--chrome`。浏览器检测仅打开空白页面并退出。

1. 辅助程序打开一次性浏览器窗口。核对华为官方登录域名，亲自输入账号密码，并按官方页面提示完成短信、图形或设备验证。只有你点击发送时才申请短信。官方授权页可能列出比心率更宽的 App 权限，请自行核对并决定是否同意。
2. 成功后浏览器关闭。终端只显示本人会话文件的路径，形如 `~/.huawei-pulse-login-…/session.json`。目录在自己的用户主目录下，Linux/macOS 文件为 `0600`。Windows 使用自己用户目录的私有 ACL。请关闭终端调试、屏幕共享及云盘同步。
3. 回到 SSH 隧道中的管理页面，在“本人会话文件”中选择该文件并点击“导入会话”。文件选择器可以直接输入完整路径。服务只保留 UID、访问令牌、刷新令牌及访问令牌到期时间。导入成功后删除本机临时副本。
4. 自动采集已启用时会立即安排一次查询。暂停状态下可以点“立即同步”。“本地已保存账号会话”和“上次上游身份确认”分别反映文件导入和上游账号/地区验证。有效身份也可能读到空窗口。
5. 显示“需要重新登录”时重复本节流程，用同一 UID 导入新会话。每个数据卷绑定一个账号；更换账号请使用独立的卷。正在采集时导入会返回 409，可在该轮结束后重试。导入新会话保留既有冷却。

若已有参考项目通过正常登录生成的本人 `session.json`，可直接从第 3 步导入。先关闭该账号的参考 Web 服务、导出 CLI 和 keepalive。本项目的日常进程独占会话维护，登录 helper 在授权结束时退出。密码、验证码、Cookie 和令牌都无需发给任何人。

## 使用与展示

- “采集设置”支持 1、5、15、30、60 分钟快捷值及自定义 60–86400 秒。选择后点击“保存”。最小值是本项目的保护设置，华为侧允许的频率未确认。手表采样和手机上传各自独立。
- 暂停只影响自动采集，当前轮次照常结束。手动同步共用同一互斥锁及冷却期。页面每 15 秒刷新**本地状态**，网页、SVG 和健康检查均只访问本服务。
- 最近五条按真实测量时间倒序，显示来源标识及展示时区。采集日志包括返回行数、有效点数、新增/修正数、耗时、HTTP 尝试及成功续期次数。没有样本时卡片显示破折号，失败时保留最后有效测量。
- 共享图片前，在 `.env` 中设 `PUBLIC_SVG=1`，可用 `SVG_SHOW_TIME=0` 隐去具体时间，再执行 `docker compose up -d`。心率数值会公开。GitHub 和代理可能缓存已经公开的图像。

只对外代理单一 HTTPS 路径。例如 Caddy 已安装在 Debian 主机时，使用自己的域名替换示例域名：

```caddyfile
pulse.example.com {
    handle /heart.svg {
        reverse_proxy 127.0.0.1:8080
    }
    handle {
        respond 404
    }
}
```

GitHub README 嵌入示例：

```markdown
![最近一次心率测量](https://pulse.example.com/heart.svg)
```

SVG 使用固定测量时间，心形动画仅用于展示，支持“减少动态效果”。GitHub 图片更新时刻受缓存影响。无需向项目提供 GitHub 仓库、写入令牌或个人健康数据。

## 持久化、备份与升级

SQLite 保存会话、样本、配置、同步履历和冷却截止时间，SVG 与数据库都在 `pulse-data` 命名卷。容器使用 UID/GID 10001、只读根文件系统，数据目录模式为 `0700`，新文件使用 `0077` 掩码。会话在数据库中以明文保存，应保护主机、卷和备份。备份可以恢复账号访问能力。

- 重启：`docker compose restart pulse`。重建：`docker compose up -d --build`。正常停止：`docker compose down`，保留卷。部署目录中的 `.env` 需单独保存。
- 一致备份：在下方命令中使用新的文件名，在可信私有目录执行。先停服务，归档整个卷（含可能存在的 WAL 文件），成功后启动服务。将归档和 `.env` 放到加密备份位置。
- 升级：先备份，再替换源码并执行 `docker compose up -d --build`。应用按顺序运行版本化迁移。回滚应用时同时使用升级前备份的新卷；旧版本会拒绝打开更新的数据库格式。

```sh
umask 077
docker compose stop pulse
docker compose run --rm -T --no-deps --entrypoint tar pulse -C /var/lib/huawei-pulse -cf - . > pulse-private-backup.tar
docker compose start pulse
```

恢复演练建议使用**新的 Compose 项目名和空卷**。先停止原维护者，准备相同的源码及私有 `.env`，验证归档完整，执行：

```sh
tar -tf pulse-private-backup.tar >/dev/null
docker compose -p huawei-pulse-restore run --rm -T --no-deps --entrypoint tar pulse -C /var/lib/huawei-pulse -xf - < pulse-private-backup.tar
docker compose -p huawei-pulse-restore up -d
```

新目录或新主机上的恢复需先执行 `docker compose -p huawei-pulse-restore build`。避免旧服务和恢复服务同时使用同一账号。数据库所属的目录必须支持本地文件锁及 SQLite WAL；默认的 Docker 本地卷符合这一部署方式。

## 测试与实机验收

Python 3.14 的测试命令如下。所有心率、会话和设备标识均为显式生成的虚构数据。Windows 激活命令可替换为 `.venv\Scripts\Activate.ps1`。

```sh
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
python -m unittest discover -s tests -v
python tests/restart_smoke.py
```

Debian 有 Docker 时可独立执行：

```sh
python3 tests/restart_smoke.py --docker
```

此命令构建镜像、使用随机命名的独立 Compose 项目和虚构账号，通过 HTTP 写入并强制重建容器，断言样本、会话、设置、状态和履历一致，最后清理测试项目。测试入口将上游替换为进程内 HTTPX MockTransport。GitHub Actions 提供同一组 Linux 验证。

**本人账号验收清单**

1. 在华为运动健康 App 正常同步一次，记录几条实际心率及测量时刻。导入本人会话，在日志确认上游身份校验时间和读取结果。
2. 在相同时区核对 bpm、时间和来源。若设备代码缺失或数据只含日汇总，记录该限制；未知来源不可标成 GT Runner 2。若格式不同，只需反馈脱敏后的键名、类型、状态和请求数，无需交出令牌或原始健康记录。
3. 保持默认间隔至少数轮，同时访问网页/SVG 和手动同步，确认运行互斥、无重复写入、HTTP 次数与日志相符。手机稍晚同步一条已有测量，检查回查结果。
4. 观察一次自然到期前后的成功续期数、上游延迟与冷却。无须主动制造限流。将服务重启，核对身份状态、间隔、样本时间及下次尝试。
5. 如果手机 App 明确已有近期测量，持续回查仍无法读取，先区分空窗口、字段不支持、授权失败和手机尚未上传。未取得这部分实测结果前，默认路线继续使用服务器云端读取。

[配置、接口、数据模型和已知边界](docs/implementation.md) · [参考提交与许可](docs/sources.md) · [测试记录](docs/verification.md)

本项目原创代码使用 [MIT License](LICENSE)。


# 测试与验证

自动化测试使用虚构的心率样本、设备标识和会话。云端请求由 HTTPX MockTransport 处理。持续集成结果可在 [GitHub Actions](https://github.com/BillBlueInnit/huawei-pulse/actions/workflows/test.yml) 查看。

| 检查 | 命令 | 验证内容 |
| --- | --- | --- |
| 单元与接口测试 | `python -m unittest discover -s tests -v` | 测量时间、去重与修正、部分成功、限流退避、互斥、设置持久化，以及 SVG 的主题与公开字段。 |
| 进程重启 | `python tests/restart_smoke.py` | 通过 HTTP 写入虚构数据并替换 Uvicorn 进程，核对会话、样本、设置和运行历史。 |
| 容器重建 | `python3 tests/restart_smoke.py --docker` | 在独立 Compose 项目中重建容器，核对命名卷中的数据后清理测试资源。 |
| 浏览器交互 | `node tests/browser_smoke.mjs <参考目录> <虚拟环境中的Python路径> --chrome` | 检查管理页鉴权、窄屏布局、间隔修改、会话导入、手动同步和 SVG 加载。 |
| 登录环境 | `node tools/login.mjs <参考目录> --check-browser --chrome` | 校验固定版本的辅助程序，并在隔离的浏览器中打开空白页。 |

## 部署后检查

1. 运行 `docker compose ps`，确认容器状态为 healthy，再请求 `/healthz` 检查本地服务。
2. 匿名请求管理页与状态接口，应返回 401。若配置了公开图片，可分别访问 `/heart.svg?theme=light` 与 `/heart.svg?theme=dark` 核对样式。对外代理应只放行图片路径。
3. 完成账号授权与首次同步后，在相同时区将最近几条测量与运动健康 App 对照；确认页面上的时间来自测量记录。
4. 查看后续轮次的实际请求数、有效点数及错误原因。上游字段、数据上传延迟和刷新令牌有效期均可能因账号或服务变化而异。

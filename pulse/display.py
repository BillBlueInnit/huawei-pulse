import os
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo
from xml.sax.saxutils import escape


LABELS = {
    "disconnected": "等待导入本人会话", "unverified": "会话已保存，等待验证",
    "running": "正在采集", "ok": "正常", "unchanged": "暂无新样本", "empty": "本次窗口没有记录",
    "rate_limited": "上游限流，等待冷却", "network": "上游连接失败，等待重试",
    "reauth": "会话失效，需要重新登录", "account_mismatch": "账号或中国大陆区域校验失败",
    "access_denied": "上游拒绝访问，请核对账号授权", "upstream_error": "上游返回未识别的错误",
    "unsupported_fields": "返回的字段不支持动态心率", "parse_error": "云端数据格式或测量时间异常",
    "partial": "部分完成，可用样本已保存", "incomplete": "查询窗口未读完",
    "interrupted": "上次采集中断", "paused": "自动采集已暂停", "local_error": "本地采集处理失败",
}


def render(config, latest, status):
    sample = latest[0] if latest else None
    value = str(sample["bpm"]) if sample else "—"
    stamp = ""
    if sample and config.svg_time:
        when = datetime.fromtimestamp(sample["measured_ms"]/1000, ZoneInfo(config.zone))
        stamp = when.strftime("%Y-%m-%d %H:%M:%S %z")
    line = stamp or ("已隐藏测量时间" if sample else "等待首条有效测量")
    # Keep account/operational details private on the shareable card.
    public = "已暂停更新" if status == "paused" else "更新暂缓" if status not in (
        "ok", "empty", "unchanged", "disconnected", "unverified", "partial") else ""
    if status == "partial":
        public = "部分更新"
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 390 150" role="img" aria-labelledby="title">
<title id="title">最近测量 · {escape(value)} bpm · {escape(line)}</title>
<style>.beat{{transform-origin:65px 75px;animation:pulse 1.6s ease-in-out infinite}}@keyframes pulse{{0%,40%,100%{{transform:scale(1)}}18%{{transform:scale(1.09)}}}}@media(prefers-reduced-motion:reduce){{.beat{{animation:none}}}}</style>
<rect width="390" height="150" rx="18" fill="#152a2b"/>
<g class="beat"><path d="M65 106C56 98 27 79 27 60C27 39 52 33 65 51C78 33 103 39 103 60C103 79 74 98 65 106Z" fill="#ff8376"/>
<path d="M38 71h14l6-11 8 23 7-16 5 4h15" fill="none" stroke="#582d32" stroke-width="3" stroke-linejoin="round"/></g>
<g font-family="system-ui,sans-serif" fill="#f0f6ed"><text x="126" y="34" font-size="14">最近测量</text>
<text x="126" y="94" font-size="56" font-weight="700">{escape(value)}</text>
<text x="243" y="91" font-size="16">bpm</text><text x="126" y="125" font-size="13">{escape(line)}</text>
<text x="370" y="32" text-anchor="end" font-size="12" fill="#ffc4ae">{escape(public)}</text></g></svg>'''
    path = config.directory / "heart.svg"
    content = svg.encode("utf8")
    if path.exists() and path.read_bytes() == content:
        return
    with tempfile.NamedTemporaryFile(dir=config.directory, delete=False) as f:
        temp = f.name
        try:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            os.unlink(temp)
            raise
    try:
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


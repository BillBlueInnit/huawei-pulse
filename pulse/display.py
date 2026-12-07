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


def profile_svg(value, theme, updated):
    light = ("#ffffff", "#d0d7de", "#1f2328", "#59636e", "#cf222e")
    dark = ("#161b22", "#30363d", "#e6edf3", "#9198a1", "#f85149")
    surface, border, text, muted, heart = dark if theme == "dark" else light
    auto = ""
    if theme == "auto":
        auto = (f"@media(prefers-color-scheme:dark){{.surface{{fill:{dark[0]};stroke:{dark[1]}}}"
                f".value{{fill:{dark[2]}}}.unit{{fill:{dark[3]}}}.heart{{fill:{dark[4]}}}}}")
    caption = ""
    title = f"Latest heart rate · {value} bpm"
    if updated:
        timestamp = updated.isoformat(sep=" ", timespec="minutes")
        label = f"Updated {timestamp[:16]} · UTC{timestamp[16:]}"
        title += " · " + label
        caption = (f'<text class="unit" x="150" y="92" text-anchor="middle" fill="{muted}" '
                   f'font-size="11.5">{escape(label)}</text>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="300" height="115" viewBox="0 0 300 115" role="img" aria-labelledby="title" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif">
<title id="title">{escape(title)}</title>
<style>{auto}.heart{{transform-origin:76px 58px}}@media(prefers-reduced-motion:no-preference){{.heart{{animation:beat 1.6s ease-in-out infinite}}}}@keyframes beat{{0%,42%,100%{{transform:scale(1)}}18%{{transform:scale(1.09)}}}}</style>
<rect class="surface" x=".5" y=".5" width="299" height="114" rx="6" fill="{surface}" stroke="{border}"/>
<g transform="translate(0,{-10 if updated else 0})">
<path class="heart" fill="{heart}" d="M76 78C71 74 53 61 53 50a13 13 0 0 1 23-8 13 13 0 0 1 23 8c0 11-18 24-23 28Z"/>
<text class="value" x="180" y="74" text-anchor="middle" fill="{text}" font-size="48" font-weight="600">{escape(value)}<tspan class="unit" dx="6" fill="{muted}" font-size="16" font-weight="400">bpm</tspan></text>
</g>{caption}
</svg>'''


def render(config, latest, status):
    sample = latest[0] if latest else None
    value = str(sample["bpm"]) if sample else "—"
    updated = datetime.fromtimestamp(sample["updated"], ZoneInfo(config.zone)) if sample else None
    for theme in ("light", "dark"):
        write_svg(config.directory / f"heart-{theme}.svg", profile_svg(value, theme, updated))
    if not config.svg_time:
        write_svg(config.directory / "heart.svg", profile_svg(value, "auto", updated))
        return
    stamp = ""
    if sample:
        when = datetime.fromtimestamp(sample["measured_ms"]/1000, ZoneInfo(config.zone))
        stamp = when.strftime("%Y-%m-%d %H:%M:%S %z")
    line = stamp or "等待首条有效测量"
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
    write_svg(config.directory / "heart.svg", svg)


def write_svg(path, svg):
    content = svg.encode("utf8")
    if path.exists() and path.read_bytes() == content:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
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


"""网页正文提取工具：抓取 URL 并转换为干净文本（禁止内网/保留地址）。"""
import ipaddress
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

from app import config as app_config
from app.services.tools.registry import Tool, ToolError, ToolParam

_MAX_REDIRECTS = 3
_SKIP_CONTAINERS = {"script", "style", "noscript", "template", "svg"}
_VOID_TAGS = {"meta", "link", "base", "img", "br", "hr", "input", "source", "area"}
_BLOCK_TAGS = {
    "p", "div", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6",
    "section", "article", "header", "footer", "blockquote", "table", "ul", "ol",
}


class _HtmlTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self._title_parts: list[str] = []
        self._parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "title":
            self._in_title = True
            return
        if tag in _SKIP_CONTAINERS:
            self._skip_depth += 1
            return
        if tag in _BLOCK_TAGS or tag == "br":
            self._parts.append(" ")

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        if tag in _BLOCK_TAGS or tag == "br":
            self._parts.append(" ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "title":
            self._in_title = False
            return
        if tag in _SKIP_CONTAINERS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if tag in _BLOCK_TAGS:
            self._parts.append(" ")

    def handle_data(self, data):
        if self._in_title:
            self._title_parts.append(data)
            return
        if self._skip_depth > 0:
            return
        text = data.strip()
        if text:
            self._parts.append(text)


def _html_to_text(html_text: str) -> tuple[str, str]:
    parser = _HtmlTextParser()
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:
        # 兜底：正则去标签
        stripped = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html_text, flags=re.I | re.S)
        stripped = re.sub(r"<[^>]+>", " ", stripped)
        return "", re.sub(r"\s+", " ", stripped).strip()
    body = re.sub(r"\s+", " ", " ".join(parser._parts)).strip()
    title = re.sub(r"\s+", " ", " ".join(parser._title_parts)).strip()
    return title, body


def _is_forbidden_ip(ip: ipaddress._BaseAddress) -> bool:
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ToolError("仅允许 http / https 协议的 URL")
    host = parsed.hostname
    if not host:
        raise ToolError("URL 缺少主机名")
    if parsed.username or parsed.password:
        raise ToolError("URL 不允许携带用户名或密码")

    host_lower = host.lower().rstrip(".")
    if host_lower == "localhost" or host_lower.endswith(".localhost"):
        raise ToolError("禁止访问本机或内网地址")

    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise ToolError("域名解析失败")

    for info in infos:
        ip_str = str(info[4][0]).split("%")[0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            raise ToolError("域名解析到非法地址")
        if _is_forbidden_ip(ip):
            raise ToolError("禁止访问内网或保留地址")


def _fetch(url: str) -> tuple[str, str, bytes]:
    current = url
    headers = {"User-Agent": "RAG-WebExtract/1.0"}
    max_bytes = app_config.TOOL_WEB_MAX_BYTES

    with httpx.Client(timeout=app_config.TOOL_WEB_TIMEOUT, follow_redirects=False) as client:
        for _ in range(_MAX_REDIRECTS + 1):
            _validate_url(current)
            try:
                with client.stream("GET", current, headers=headers) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location")
                        if not location:
                            raise ToolError(f"重定向缺少 Location（HTTP {resp.status_code}）")
                        current = urljoin(current, location)
                        continue
                    if resp.status_code >= 400:
                        raise ToolError(f"目标页面返回错误（HTTP {resp.status_code}）")
                    content_type = resp.headers.get("content-type", "")
                    chunks = []
                    total = 0
                    for chunk in resp.iter_bytes():
                        remaining = max_bytes - total
                        if remaining <= 0:
                            break
                        chunks.append(chunk[:remaining])
                        total += min(len(chunk), remaining)
                        if total >= max_bytes:
                            break
                    return current, content_type, b"".join(chunks)
            except ToolError:
                raise
            except httpx.TimeoutException:
                raise ToolError("目标页面请求超时")
            except Exception:
                raise ToolError("目标页面请求失败，请检查 URL 或网络")
    raise ToolError("重定向次数超过限制")


def extract_url(url: str) -> dict:
    """抓取并清洗网页正文（复用 SSRF 防护），供 web_extract 工具与网页数据源同步共用。"""
    url = (url or "").strip()
    if not url:
        raise ToolError("url 不能为空")

    final_url, content_type, data = _fetch(url)
    decoded = data.decode("utf-8", errors="ignore")
    looks_html = "html" in content_type.lower() or decoded.lstrip().lower().startswith(
        ("<!doctype html", "<html")
    )
    if looks_html:
        title, body = _html_to_text(decoded)
    else:
        title = ""
        body = re.sub(r"\s+", " ", decoded).strip()

    max_chars = app_config.TOOL_WEB_MAX_CHARS
    truncated = len(body) > max_chars
    text = body[:max_chars]
    return {
        "url": final_url,
        "title": title,
        "text": text,
        "truncated": truncated,
        "summary": f"已提取 {final_url} 正文 {len(text)} 字",
    }


def _run(args: dict, context: dict) -> dict:
    return extract_url(args.get("url") or "")


TOOL = Tool(
    name="web_extract",
    description="抓取指定 URL 的网页正文并转为干净文本（仅 http/https，禁止内网与保留地址）",
    params=[
        ToolParam("url", "string", True, "要抓取的网页地址（http:// 或 https://）"),
    ],
    handler=_run,
    timeout=app_config.TOOL_WEB_TIMEOUT,
)

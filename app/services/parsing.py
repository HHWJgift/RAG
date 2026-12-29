"""文档解析（MarkItDown + 智谱 OCR 降级）与切片。"""
import base64
import io
import os
import re

import httpx
from markitdown import MarkItDown

from app.config import (
    ASR_API_KEY,
    ASR_API_URL,
    ASR_MODEL,
    ASR_TIMEOUT,
    AUDIO_VIDEO_EXTS,
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    GLM_BASE_URL,
    GLM_OCR_MODEL,
    IMAGE_EXTS,
    IMAGE_MAX_HEIGHT,
    IMAGE_MAX_WIDTH,
    MEDIA_MAX_DURATION_SECONDS,
    MEDIA_MAX_BYTES,
    OCR_MIME_TYPES,
    TEXT_EXTS,
    ZHIPU_API_KEY,
)

markitdown = MarkItDown()

# 扫描件 PDF 逐页渲染 OCR 限制
_PDF_OCR_MAX_PAGES = 20
_PDF_OCR_RENDER_SCALE = 2.0


def _validate_image_resolution(data: bytes) -> None:
    """校验图片可解析且分辨率不超过配置上限。"""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
    except Exception as exc:
        raise ValueError(f"图片解析失败: {exc}")
    if width > IMAGE_MAX_WIDTH or height > IMAGE_MAX_HEIGHT:
        raise ValueError(
            f"图片分辨率超过限制（最大 {IMAGE_MAX_WIDTH}x{IMAGE_MAX_HEIGHT}，当前 {width}x{height}）"
        )


def _probe_media_duration(data: bytes, ext: str) -> float | None:
    """尝试用 mutagen 探测音视频时长（秒）；探测不到返回 None。"""
    try:
        import mutagen
    except Exception:
        return None

    audio = None
    try:
        audio = mutagen.File(io.BytesIO(data))
    except Exception:
        audio = None
    if audio is None:
        try:
            from mutagen.mp3 import MP3
            from mutagen.mp4 import MP4
            from mutagen.wave import WAVE

            cls = {".mp3": MP3, ".m4a": MP4, ".mp4": MP4, ".mov": MP4, ".wav": WAVE}.get(ext)
            if cls is not None:
                audio = cls(io.BytesIO(data))
        except Exception:
            audio = None
    if audio is None or getattr(audio, "info", None) is None:
        return None
    length = getattr(audio.info, "length", None)
    try:
        return float(length) if length is not None else None
    except (TypeError, ValueError):
        return None


def validate_media_file(data: bytes, filename: str) -> float | None:
    """校验音视频大小与时长，返回探测到的时长（秒，可能为 None）。"""
    ext = os.path.splitext(filename)[1].lower()
    if len(data) > MEDIA_MAX_BYTES:
        raise ValueError(f"媒体文件超过大小限制（最大 {MEDIA_MAX_BYTES} 字节）")
    duration = _probe_media_duration(data, ext)
    if duration is not None and duration > MEDIA_MAX_DURATION_SECONDS:
        raise ValueError(
            f"音视频时长超过限制（最大 {MEDIA_MAX_DURATION_SECONDS} 秒，当前 {int(duration)} 秒）"
        )
    return duration


def _transcribe_with_asr(data: bytes, filename: str) -> list[dict]:
    """调用 ASR 服务（OpenAI 兼容 / 智谱转写接口）获取带时间戳的分段。"""
    if not ASR_API_URL:
        raise RuntimeError("未配置 ASR 服务：请在环境变量中设置 ASR_API_URL")
    if not ASR_API_KEY:
        raise RuntimeError("未配置 ASR 服务：请在环境变量中设置 ASR_API_KEY（或 ZHIPU_API_KEY）")

    headers = {"Authorization": f"Bearer {ASR_API_KEY}"}
    files = {"file": (filename, data, "application/octet-stream")}
    form = {"model": ASR_MODEL, "response_format": "verbose_json"}
    try:
        with httpx.Client(timeout=ASR_TIMEOUT) as client:
            resp = client.post(ASR_API_URL, headers=headers, data=form, files=files)
    except httpx.TimeoutException:
        raise RuntimeError("ASR 转写请求超时")
    except Exception:
        raise RuntimeError("ASR 转写请求失败，请检查 ASR_API_URL 与网络")
    if resp.status_code >= 400:
        raise RuntimeError(f"ASR 服务返回错误（HTTP {resp.status_code}）")
    try:
        body = resp.json()
    except Exception:
        raise RuntimeError("ASR 服务返回非 JSON 响应")

    segments: list[dict] = []
    raw_segments = body.get("segments")
    if isinstance(raw_segments, list) and raw_segments:
        for seg in raw_segments:
            if not isinstance(seg, dict):
                continue
            text = str(seg.get("text") or "").strip()
            if not text:
                continue
            try:
                start = float(seg.get("start") or 0.0)
            except (TypeError, ValueError):
                start = 0.0
            try:
                end = float(seg.get("end") or start)
            except (TypeError, ValueError):
                end = start
            segments.append({"start": start, "end": end, "text": text})
    else:
        text = str(body.get("text") or "").strip()
        if text:
            segments.append({"start": 0.0, "end": 0.0, "text": text})
    if not segments:
        raise RuntimeError("ASR 转写结果为空")
    return segments


def transcribe_media(filename: str, data: bytes) -> list[dict]:
    """音视频转写并切片：返回 [{"text", "timestamp", "frame_pos"}]，来源可回到第几秒。"""
    validate_media_file(data, filename)
    segments = _transcribe_with_asr(data, filename)

    chunks: list[dict] = []
    buffer_texts: list[str] = []
    buffer_len = 0
    buffer_start: float | None = None
    for segment in segments:
        text = segment["text"].strip()
        if not text:
            continue
        if buffer_start is None:
            buffer_start = segment["start"]
        if buffer_len and buffer_len + len(text) > CHUNK_SIZE:
            chunks.append({
                "text": "\n".join(buffer_texts),
                "timestamp": round(float(buffer_start or 0.0), 3),
                "frame_pos": int(buffer_start or 0),
            })
            buffer_texts = []
            buffer_len = 0
            buffer_start = segment["start"]
        buffer_texts.append(text)
        buffer_len += len(text)
    if buffer_texts:
        chunks.append({
            "text": "\n".join(buffer_texts),
            "timestamp": round(float(buffer_start or 0.0), 3),
            "frame_pos": int(buffer_start or 0),
        })
    if not chunks:
        raise RuntimeError("音视频转写结果为空")
    return chunks


def _parse_pdf_with_glm_ocr(data: bytes) -> str:
    """扫描件 PDF：逐页渲染为 PNG，再分别调用智谱 OCR，最后拼接文本。"""
    if not ZHIPU_API_KEY:
        raise RuntimeError("触发扫描件 PDF OCR 但未配置 ZHIPU_API_KEY")
    try:
        import pypdfium2 as pdfium
    except ImportError:
        raise RuntimeError("缺少 PDF 渲染依赖 pypdfium2，无法对扫描件 PDF 执行 OCR")

    try:
        pdf = pdfium.PdfDocument(data)
    except Exception as exc:
        raise RuntimeError(f"PDF 文件解析失败: {exc}")

    try:
        page_count = len(pdf)
        if page_count == 0:
            raise RuntimeError("PDF 文件没有页面")
        if page_count > _PDF_OCR_MAX_PAGES:
            print(
                f"扫描件 PDF 页数 {page_count} 超过上限 {_PDF_OCR_MAX_PAGES}，"
                f"仅识别前 {_PDF_OCR_MAX_PAGES} 页"
            )

        page_texts: list[str] = []
        for index in range(min(page_count, _PDF_OCR_MAX_PAGES)):
            page = pdf[index]
            try:
                bitmap = page.render(scale=_PDF_OCR_RENDER_SCALE)
                pil_image = bitmap.to_pil()
                buffer = io.BytesIO()
                pil_image.save(buffer, format="PNG")
                page_png = buffer.getvalue()
            except Exception as exc:
                raise RuntimeError(f"PDF 第 {index + 1} 页渲染失败: {exc}")
            finally:
                try:
                    page.close()
                except Exception:
                    pass
            try:
                page_text = _parse_with_glm_ocr(page_png, ".png")
            except Exception as exc:
                raise RuntimeError(f"PDF 第 {index + 1} 页 OCR 失败: {exc}")
            if page_text and page_text.strip():
                page_texts.append(page_text.strip())

        merged = "\n\n".join(page_texts).strip()
        if not merged:
            raise RuntimeError("扫描件 PDF 未识别出任何文字")
        return merged
    finally:
        try:
            pdf.close()
        except Exception:
            pass


def _parse_with_glm_ocr(data: bytes, ext: str) -> str:
    if not ZHIPU_API_KEY:
        raise RuntimeError("触发智谱 OCR 降级但未配置 ZHIPU_API_KEY")
    base64_str = base64.b64encode(data).decode("utf-8")
    mime = OCR_MIME_TYPES.get(ext, "image/jpeg")
    payload = {
        "model": GLM_OCR_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "请提取图片中的所有文字并直接返回"},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{base64_str}"},
                    },
                ],
            }
        ],
    }
    headers = {"Authorization": f"Bearer {ZHIPU_API_KEY}"}
    with httpx.Client(timeout=300) as client:
        resp = client.post(
            f"{GLM_BASE_URL}/chat/completions",
            headers=headers,
            json=payload,
        )
        resp.raise_for_status()
        result = resp.json()
        return result["choices"][0]["message"]["content"]


def parse_document(filename: str, data: bytes) -> str:
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".doc":
        raise ValueError("暂不支持老版 .doc 格式，请将文件另存为 .docx 或 .pdf 后重新上传。")
    if ext in TEXT_EXTS:
        for encoding in ("utf-8", "gb18030", "latin-1"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="ignore")
    if ext in IMAGE_EXTS:
        # 图片：直接 OCR 提取文字（原图由上传流程存 MinIO 以便预览）
        _validate_image_resolution(data)
        print("图片文件触发智谱 OCR 提字...")
        return _parse_with_glm_ocr(data, ext)
    if ext in AUDIO_VIDEO_EXTS:
        raise ValueError("音视频文件请通过转写流程处理")

    result = markitdown.convert_stream(io.BytesIO(data), file_extension=ext)
    text = getattr(result, "text_content", None) or getattr(result, "markdown", None) or ""
    text = str(text)

    if len(text.replace(" ", "")) > 50:
        return text
    if ext == ".pdf":
        print("检测到疑似扫描件 PDF，逐页渲染后触发智谱 OCR 降级...")
        try:
            return _parse_pdf_with_glm_ocr(data)
        except Exception as exc:
            raise RuntimeError(f"扫描件 PDF OCR 失败: {exc}")
    return text


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", text) if p.strip()]
    chunks: list[str] = []
    current = ""

    for para in paragraphs:
        if len(para) <= size:
            if current and len(current) + len(para) + 1 > size:
                chunks.append(current)
                current = (current[-overlap:] + "\n" + para) if overlap else para
            else:
                current = f"{current}\n{para}" if current else para
            continue

        if current:
            chunks.append(current)
            current = ""

        sentences = re.split(r"(?<=[。！？!?；;])", para)
        buf = ""
        for sentence in sentences:
            if not sentence:
                continue
            if buf and len(buf) + len(sentence) > size:
                chunks.append(buf)
                buf = (buf[-overlap:] + sentence) if overlap else sentence
            else:
                buf += sentence
        if buf.strip():
            current = buf

    if current.strip():
        chunks.append(current)

    # 兜底硬切：没有标点的超长段落按 CHUNK_SIZE 强制切分，避免单块爆表
    step = max(1, size - overlap)
    result: list[str] = []
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue
        if len(chunk) <= size:
            result.append(chunk)
            continue
        for start in range(0, len(chunk), step):
            piece = chunk[start:start + size].strip()
            if piece:
                result.append(piece)
    return result

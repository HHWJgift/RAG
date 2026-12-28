"""文档解析（MarkItDown + 智谱 OCR 降级）与切片。"""
import base64
import io
import os
import re

import httpx
from markitdown import MarkItDown

from app.config import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    GLM_BASE_URL,
    GLM_OCR_MODEL,
    OCR_MIME_TYPES,
    TEXT_EXTS,
    ZHIPU_API_KEY,
)

markitdown = MarkItDown()

# 扫描件 PDF 逐页渲染 OCR 限制
_PDF_OCR_MAX_PAGES = 20
_PDF_OCR_RENDER_SCALE = 2.0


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
    if ext in {".png", ".jpg", ".jpeg"}:
        print("检测到疑似扫描件，触发智谱 OCR 降级...")
        return _parse_with_glm_ocr(data, ext)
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

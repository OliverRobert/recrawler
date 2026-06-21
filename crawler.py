import io
import os
import re
import time
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin, urlparse

import requests
import torch
from bs4 import BeautifulSoup
from PIL import Image
from playwright.sync_api import sync_playwright
from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small

crawl_progress = {
    "status": "idle",
    "current": 0,
    "total": 0,
    "message": "等待任务...",
}

_model = None
_preprocess = None
_categories: List[str] = []


def _should_stop(stop_event) -> bool:
    return stop_event is not None and stop_event.is_set()


def _set_stopped_message(message: str = "任务已手动终止"):
    crawl_progress["status"] = "stopped"
    crawl_progress["message"] = message


def _normalize_label(text: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _build_target_aliases(target_label: Optional[str]) -> Set[str]:
    target = _normalize_label(target_label)
    alias_map = {
        "cat": {
            "cat", "kitty", "kitten", "feline", "tabby", "persiancat",
            "siamesecat", "egyptiancat", "tigercat",
        },
        "dog": {
            "dog", "puppy", "canine", "hound", "retriever", "shepherd",
            "terrier", "bulldog", "poodle", "beagle", "husky", "labrador",
            "spitz", "mastiff", "chihuahua", "pug",
        },
        "bird": {"bird", "avian"},
        "panda": {"panda", "giantpanda"},
        "tiger": {"tiger", "tigercat"},
        "lion": {"lion"},
        "rabbit": {"rabbit", "bunny", "hare"},
        "horse": {"horse"},
        "cow": {"cow"},
        "elephant": {"elephant"},
        "zebra": {"zebra"},
        "bear": {"bear"},
    }

    aliases = {target} if target else set()
    aliases.update(alias_map.get(target, set()))
    return {alias for alias in aliases if alias}


def _load_ai_model():
    global _model, _preprocess, _categories
    if _model is not None and _preprocess is not None and _categories:
        return

    try:
        weights = MobileNet_V3_Small_Weights.DEFAULT
        _model = mobilenet_v3_small(weights=weights)
        _model.eval()
        _preprocess = weights.transforms()
        meta = getattr(weights, "meta", {}) or {}
        _categories = meta.get("categories", []) or []
        print("🧠 [AI 引擎激活] MobileNetV3 模型加载成功")
    except Exception as e:
        _model = None
        _preprocess = None
        _categories = []
        print(f"⚠️ [AI 引擎] 模型加载失败，已自动降级为普通抓取模式: {e}")


def _image_matches_target(image_bytes: bytes, target_label: Optional[str]) -> bool:
    target = _normalize_label(target_label)
    if not target:
        return True

    if _model is None or _preprocess is None or not _categories:
        _load_ai_model()
        if _model is None or _preprocess is None or not _categories:
            return True

    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        tensor = _preprocess(img).unsqueeze(0)

        with torch.no_grad():
            output = _model(tensor)

        probabilities = torch.nn.functional.softmax(output[0], dim=0)
        topk = min(5, probabilities.shape[0])
        _, indices = torch.topk(probabilities, k=topk)
        predicted_labels = [_categories[i] for i in indices.tolist() if 0 <= i < len(_categories)]

        aliases = _build_target_aliases(target)
        for label in predicted_labels:
            normalized = _normalize_label(label)
            if any(alias in normalized or normalized in alias for alias in aliases):
                return True
        return False
    except Exception as e:
        print(f"⚠️ [AI 筛选] 识别失败，默认保留图片：{e}")
        return True


def _normalize_media_types(options: Dict) -> Set[str]:
    selected = options.get("media_types")
    allowed = {"image", "audio", "video"}
    if isinstance(selected, (list, tuple, set)) and selected:
        normalized = {str(item).strip().lower() for item in selected}
        normalized = normalized & allowed
        return normalized or allowed
    return allowed


def _normalize_limits(options: Dict) -> Dict[str, int]:
    raw = options.get("limits") or {}
    result = {}
    for key in ("image", "audio", "video"):
        try:
            value = int(raw.get(key, 0) or 0)
        except Exception:
            value = 0
        result[key] = max(0, value)
    return result


def _normalize_image_filter(options: Dict) -> Dict[str, int]:
    raw = options.get("image_filter") or {}
    try:
        min_width = int(raw.get("min_width", 0) or 0)
    except Exception:
        min_width = 0
    try:
        min_height = int(raw.get("min_height", 0) or 0)
    except Exception:
        min_height = 0
    return {
        "enabled": bool(raw.get("enabled", False)),
        "exclude_svg": bool(raw.get("exclude_svg", True)),
        "min_width": max(0, min_width),
        "min_height": max(0, min_height),
    }


def _all_limits_reached(saved_counts: Dict[str, int], limits: Dict[str, int]) -> bool:
    has_active_limit = False
    for key, limit in limits.items():
        if limit > 0:
            has_active_limit = True
            if saved_counts.get(key, 0) < limit:
                return False
    return has_active_limit


def can_fetch(url, user_agent="*"):
    return True


def start_crawl_task(target_url, db_manager, options=None, stop_event=None):
    """基于 Playwright 的多媒体资源采集引擎。"""
    global crawl_progress
    options = options or {}

    media_types = _normalize_media_types(options)
    limits = _normalize_limits(options)
    image_filter = _normalize_image_filter(options)
    target_label = (options.get("target_label") or "").strip()

    crawl_progress["status"] = "crawling"
    crawl_progress["current"] = 0
    crawl_progress["total"] = 0
    crawl_progress["message"] = "正在初始化网络数据采集引擎..."

    cleaned_resources: List[Tuple[str, str]] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--autoplay-policy=no-user-gesture-required", "--mute-audio"],
            )
            context = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                )
            )
            page = context.new_page()

            def intercept_response(response):
                if _should_stop(stop_event):
                    return
                url = response.url
                if not url.startswith("http"):
                    return

                content_type = response.headers.get("content-type", "").lower()
                if ".svg" in url.lower() or "svg" in content_type:
                    return

                lower_url = url.lower()
                if any(ext in lower_url for ext in [".mp4", ".webm", ".mkv", ".flv", ".m3u8"]):
                    cleaned_resources.append((url, "video"))
                elif "video/" in content_type:
                    cleaned_resources.append((url, "video"))
                elif any(ext in lower_url for ext in [".mp3", ".wav", ".aac", ".ogg", ".m4a"]):
                    cleaned_resources.append((url, "audio"))
                elif "audio/" in content_type:
                    cleaned_resources.append((url, "audio"))
                elif any(ext in lower_url for ext in [".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif"]):
                    cleaned_resources.append((url, "image"))
                elif "image/" in content_type and "gif" not in content_type:
                    cleaned_resources.append((url, "image"))

            page.on("response", intercept_response)

            page.goto(target_url, timeout=45000, wait_until="domcontentloaded")
            page.wait_for_timeout(1500)

            crawl_progress["message"] = "正在解析网页结构，模拟动态滚动以加载完整内容..."
            for _ in range(5):
                if _should_stop(stop_event):
                    _set_stopped_message()
                    browser.close()
                    return
                try:
                    page.evaluate("window.scrollBy(0, window.innerHeight);")
                except Exception:
                    pass
                page.wait_for_timeout(1000)

            crawl_progress["message"] = "正在分析网页元素，提取多媒体资源链接..."
            content = page.content()
            soup = BeautifulSoup(content, "html.parser")

            for img in soup.find_all("img"):
                if _should_stop(stop_event):
                    _set_stopped_message()
                    browser.close()
                    return
                for attr in ["src", "data-src", "data-original", "data-lazy", "srcset"]:
                    src = img.get(attr)
                    if src:
                        if attr == "srcset":
                            src = src.split(",")[0].strip().split(" ")[0]
                        cleaned_resources.append((urljoin(target_url, src), "image"))
                        break

            for media in soup.find_all(["audio", "video", "source"]):
                if _should_stop(stop_event):
                    _set_stopped_message()
                    browser.close()
                    return
                for attr in ["src", "data-src", "data-url"]:
                    src = media.get(attr)
                    if src:
                        full_url = urljoin(target_url, src)
                        res_type = "video" if "video" in media.name or src.lower().endswith((".mp4", ".mkv", ".webm")) else "audio"
                        cleaned_resources.append((full_url, res_type))
                        break

            for a in soup.find_all("a"):
                if _should_stop(stop_event):
                    _set_stopped_message()
                    browser.close()
                    return
                href = a.get("href")
                if href:
                    full_url = urljoin(target_url, href)
                    lower_url = full_url.lower()
                    if any(ext in lower_url for ext in [".mp4", ".webm", ".mkv"]):
                        cleaned_resources.append((full_url, "video"))
                    elif any(ext in lower_url for ext in [".mp3", ".wav", ".ogg", ".aac"]):
                        cleaned_resources.append((full_url, "audio"))

            browser.close()

        unique_resources: List[Tuple[str, str]] = []
        seen: Set[Tuple[str, str]] = set()
        for res_url, res_type in cleaned_resources:
            if res_type not in media_types:
                continue
            if not res_url.startswith("http") or "data:image" in res_url:
                continue
            lower_url = res_url.lower()
            if ".svg" in lower_url or "svg+xml" in lower_url:
                continue
            key = (res_url, res_type)
            if key in seen:
                continue
            seen.add(key)
            unique_resources.append(key)

        total_res = len(unique_resources)
        crawl_progress["total"] = total_res

        if total_res == 0:
            crawl_progress["status"] = "finished"
            crawl_progress["message"] = "分析完成，未检测到有效的多媒体资源链接。"
            return

        save_dir = os.path.join("static", "downloaded")
        os.makedirs(save_dir, exist_ok=True)
        saved_counts = {"image": 0, "audio": 0, "video": 0}
        saved_total = 0

        session = requests.Session()
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": target_url,
        }

        for index, (res_url, res_type) in enumerate(unique_resources, start=1):
            if _should_stop(stop_event):
                _set_stopped_message()
                return

            if limits.get(res_type, 0) > 0 and saved_counts[res_type] >= limits[res_type]:
                continue

            crawl_progress["current"] = index
            crawl_progress["message"] = f"正在验证并转存第 {index}/{total_res} 个资源 ({res_type})..."

            try:
                if _should_stop(stop_event):
                    _set_stopped_message()
                    return

                if ".m3u8" in res_url.lower():
                    if res_type == "video":
                        if limits.get("video", 0) > 0 and saved_counts["video"] >= limits["video"]:
                            continue
                        title = f"【HLS流媒体】网络在线流_{index}"
                        db_manager.insert_resource(title, res_url, res_url, res_type)
                        saved_counts["video"] += 1
                        saved_total += 1
                        if _all_limits_reached(saved_counts, limits):
                            break
                    continue

                parsed_path = urlparse(res_url).path
                ext = os.path.splitext(parsed_path)[1].lower()
                if not ext or len(ext) > 5:
                    ext = ".jpg" if res_type == "image" else (".mp3" if res_type == "audio" else ".mp4")

                res_response = session.get(res_url, headers=headers, timeout=20, stream=True)
                res_response.raise_for_status()

                buffer = io.BytesIO()
                for chunk in res_response.iter_content(chunk_size=1024 * 64):
                    if _should_stop(stop_event):
                        _set_stopped_message()
                        buffer.close()
                        return
                    if chunk:
                        buffer.write(chunk)
                res_data = buffer.getvalue()
                buffer.close()

                if res_type == "image" and image_filter["enabled"]:
                    if not _image_matches_target(res_data, target_label):
                        continue

                if limits.get(res_type, 0) > 0 and saved_counts[res_type] >= limits[res_type]:
                    continue

                filename = f"res_{index}_{int(time.time() * 1000)}{ext}"
                filename = re.sub(r'[\\/:*?"<>|]', '', filename)
                local_path = os.path.join(save_dir, filename)

                with open(local_path, "wb") as f:
                    f.write(res_data)

                title = f"【{res_type.upper()}】" + os.path.splitext(filename)[0]
                db_manager.insert_resource(title, res_url, local_path.replace("\\", "/"), res_type)
                saved_counts[res_type] += 1
                saved_total += 1

                if _all_limits_reached(saved_counts, limits):
                    break

            except Exception as e_res:
                print(f"数据保存失败: {res_url}, 原因: {e_res}")
                continue

        crawl_progress["status"] = "finished"
        crawl_progress["message"] = f"采集完成！系统成功本地化存储了 {saved_total} 个多媒体资源。"

    except Exception as e:
        if _should_stop(stop_event):
            _set_stopped_message()
        else:
            crawl_progress["status"] = "error"
            crawl_progress["message"] = f"网络数据采集异常: {str(e)}"

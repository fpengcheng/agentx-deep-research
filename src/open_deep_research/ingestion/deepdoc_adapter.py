"""Optional DeepDoc adapter for strong PDF parsing."""

from __future__ import annotations

import base64
import concurrent.futures
import os
import re
import sys
import types
from io import BytesIO
from pathlib import Path
from typing import Any

from open_deep_research.ingestion.document_blocks import build_parse_quality_report
from open_deep_research.ingestion.html_parser import ParsedDocument
from open_deep_research.ingestion.parser_output_adapter import ParserOutputAdapter
from open_deep_research.ingestion.pdf_position_metadata import normalize_pdf_item_metadata


class DeepDocPDFParser:
    """AgentX-owned DeepDoc PDF parser runtime.

    The adapter is optional by design: tests can mock it, and runtime falls back
    cleanly when model dependencies are unavailable.
    """

    parser_version = "agentx-deepdoc-v1"

    def __init__(
        self,
        *,
        parser_factory: Any | None = None,
        parser_mode: str = "auto",
    ) -> None:
        self.runtime_root = Path(__file__).resolve().parents[1] / "vendor" / "deepdoc_runtime"
        self.parser_factory = parser_factory
        self.parser_mode = parser_mode
        self.adapter = ParserOutputAdapter()

    def is_available(self) -> bool:
        return self.availability_status()["available"]

    def availability_status(self) -> dict:
        try:
            self._parser_class()
        except Exception as exc:
            return {
                "available": False,
                "parser": self.parser_version,
                "reason": type(exc).__name__,
                "message": str(exc),
                "runtime_root": str(self.runtime_root),
            }
        return {
            "available": True,
            "parser": self.parser_version,
            "reason": None,
            "message": None,
            "runtime_root": str(self.runtime_root),
        }

    def parse_file(
        self,
        path: str | Path,
        *,
        content_type: str | None = "application/pdf",
        parser_mode: str | None = None,
    ) -> ParsedDocument:
        self._configure_pillow_limits()
        resolved_mode = self._resolve_parser_mode(parser_mode)
        parser = self._build_parser(parser_mode=resolved_mode)
        deepdoc_zoom = self._safe_zoomin_for_pdf(path)
        raw_items = self._parse_into_bboxes(parser, path, zoomin=deepdoc_zoom)
        raw_items, reading_order_trace = self._apply_column_aware_reading_order(raw_items or [])
        items = []
        for index, item in enumerate(raw_items or []):
            if not isinstance(item, dict):
                continue
            normalized_item = self._normalize_raw_item({**item, "index": index})
            items.append(normalize_pdf_item_metadata(normalized_item))
        blocks = self.adapter.adapt(
            items,
            document_id="",
            parser_name_override=self.parser_version,
        )
        parse_quality = build_parse_quality_report(parser=self.parser_version, blocks=blocks)
        clean_text = "\n\n".join(block.text for block in blocks).strip()
        table_count = len([block for block in blocks if block.block_type.value == "table"])
        image_count = len([block for block in blocks if block.block_type.value == "image"])
        return ParsedDocument(
            title=None,
            clean_text=clean_text,
            content_type=content_type,
            blocks=blocks,
            parse_quality=parse_quality,
            metadata={
                "low_content": len(clean_text) < 500,
                "structured_blocks": [block.to_dict() for block in blocks],
                "parse_quality": parse_quality.to_dict(),
                "pdf_parse_trace": {
                    "selected_parser": self.parser_version,
                    "parser_mode": resolved_mode,
                    "parser_attempts": [
                        {
                            "parser": self.parser_version,
                            "status": "success",
                            "reason": None,
                            "zoomin": deepdoc_zoom,
                            "parser_mode": resolved_mode,
                        }
                    ],
                    "zoomin": deepdoc_zoom,
                    "block_count": len(blocks),
                    "table_count": table_count,
                    "image_count": image_count,
                    "reading_order": reading_order_trace,
                },
            },
        )

    def _parse_into_bboxes(self, parser: Any, path: str | Path, *, zoomin: int) -> Any:
        path = Path(path)

        def parse() -> Any:
            try:
                return parser.parse_into_bboxes(str(path), zoomin=zoomin)
            except TypeError:
                try:
                    return parser.parse_into_bboxes(str(path))
                except TypeError:
                    return parser.parse_into_bboxes(path.read_bytes())

        if os.environ.get("AGENTX_DEEPDOC_THREAD_ISOLATION", "1") == "0":
            return parse()
        # The vendored DeepDoc runtime internally uses asyncio.run() in its OCR launcher.
        # AgentX workspace ingestion runs inside async workers, so invoking it
        # on the same thread raises "asyncio.run() cannot be called from a
        # running event loop". Keep the vendored runtime isolated in a worker
        # thread so DeepDoc can own its event loop.
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(parse).result()

    def _apply_column_aware_reading_order(self, raw_items: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Sort DeepDoc boxes by page, inferred reading column, then vertical position.

        The vendored DeepDoc runtime can assign ``col_id`` values, but the
        ``parse_into_bboxes`` path may still return boxes in y-first order. That
        interleaves two-column papers before AgentX chunking. This adapter-level
        pass derives stable reading columns from major text spans and keeps
        narrow formula fragments inside the column they overlap.
        """

        items = [item for item in raw_items if isinstance(item, dict)]
        if len(items) < 2:
            return items, {"route": "agentx_column_aware_bbox_sort_v1", "page_count": 0, "columnar_pages": 0}

        by_page: dict[int, list[tuple[int, dict[str, Any]]]] = {}
        passthrough: list[tuple[int, dict[str, Any]]] = []
        for index, item in enumerate(items):
            page_num = self._item_page_number(item)
            if page_num is None:
                passthrough.append((index, item))
                continue
            by_page.setdefault(page_num, []).append((index, item))

        sorted_items: list[dict[str, Any]] = []
        pages_trace: list[dict[str, Any]] = []
        columnar_pages = 0
        for page_num in sorted(by_page):
            page_entries = by_page[page_num]
            columns = self._infer_reading_columns([item for _, item in page_entries])
            if len(columns) > 1:
                columnar_pages += 1
            for _, item in page_entries:
                reading_col = self._reading_column_for_item(item, columns)
                metadata = dict(item.get("metadata") or {})
                if len(columns) > 1:
                    metadata.setdefault("parser.reading_column", reading_col)
                    metadata.setdefault("parser.reading_order_route", "agentx_column_aware_bbox_sort_v1")
                    item["metadata"] = metadata
                item["_agentx_reading_col"] = reading_col
            page_entries.sort(
                key=lambda entry: (
                    self._reading_column_for_item(entry[1], columns),
                    self._item_top(entry[1]),
                    self._item_left(entry[1]),
                    entry[0],
                )
            )
            sorted_items.extend(item for _, item in page_entries)
            pages_trace.append(
                {
                    "page_number": page_num,
                    "column_count": len(columns),
                    "columns": [
                        {
                            "left": round(column["left"], 2),
                            "right": round(column["right"], 2),
                        }
                        for column in columns
                    ],
                }
            )

        sorted_items.extend(item for _, item in sorted(passthrough, key=lambda entry: entry[0]))
        for item in sorted_items:
            item.pop("_agentx_reading_col", None)
        return sorted_items, {
            "route": "agentx_column_aware_bbox_sort_v1",
            "page_count": len(by_page),
            "columnar_pages": columnar_pages,
            "pages": pages_trace,
        }

    @classmethod
    def _infer_reading_columns(cls, page_items: list[dict[str, Any]]) -> list[dict[str, float]]:
        boxes = []
        for item in page_items:
            left = cls._item_left(item)
            right = cls._item_right(item)
            if right <= left:
                continue
            width = right - left
            layout_type = str(item.get("layout_type") or "").strip().lower()
            doc_type = str(item.get("doc_type_kwd") or "").strip().lower()
            if layout_type in {"table", "figure", "equation"} or doc_type in {"table", "figure", "image", "equation"}:
                continue
            boxes.append({"left": left, "right": right, "width": width})
        if len(boxes) < 4:
            return cls._fallback_single_column(page_items)

        page_left = min(box["left"] for box in boxes)
        page_right = max(box["right"] for box in boxes)
        page_width = page_right - page_left
        if page_width <= 0:
            return cls._fallback_single_column(page_items)

        min_major_width = max(90.0, page_width * 0.28)
        max_column_width = page_width * 0.72
        major_boxes = [
            box
            for box in boxes
            if min_major_width <= box["width"] <= max_column_width
        ]
        if len(major_boxes) < 4:
            return cls._fallback_single_column(page_items)

        x0s = sorted(box["left"] for box in major_boxes)
        gap_threshold = max(70.0, page_width * 0.18)
        groups: list[list[float]] = [[x0s[0]]]
        for x0 in x0s[1:]:
            if x0 - groups[-1][-1] >= gap_threshold:
                groups.append([x0])
            else:
                groups[-1].append(x0)
        groups = [group for group in groups if len(group) >= 2]
        if len(groups) < 2:
            return cls._fallback_single_column(page_items)

        columns = []
        for group in groups:
            group_left = min(group)
            members = [box for box in major_boxes if min(abs(box["left"] - x0) for x0 in group) <= gap_threshold / 2]
            columns.append(
                {
                    "left": min(box["left"] for box in members) if members else group_left,
                    "right": max(box["right"] for box in members) if members else group_left,
                }
            )
        return sorted(columns, key=lambda column: column["left"])

    @classmethod
    def _fallback_single_column(cls, page_items: list[dict[str, Any]]) -> list[dict[str, float]]:
        lefts = [cls._item_left(item) for item in page_items]
        rights = [cls._item_right(item) for item in page_items]
        return [{"left": min(lefts or [0.0]), "right": max(rights or [0.0])}]

    @classmethod
    def _reading_column_for_item(cls, item: dict[str, Any], columns: list[dict[str, float]]) -> int:
        if len(columns) <= 1:
            return 0
        left = cls._item_left(item)
        right = cls._item_right(item)
        center = (left + right) / 2.0
        best_index = 0
        best_score = float("-inf")
        for index, column in enumerate(columns):
            overlap = max(0.0, min(right, column["right"]) - max(left, column["left"]))
            column_center = (column["left"] + column["right"]) / 2.0
            score = overlap * 10.0 - abs(center - column_center)
            if score > best_score:
                best_index = index
                best_score = score
        return best_index

    @staticmethod
    def _item_page_number(item: dict[str, Any]) -> int | None:
        try:
            return int(item.get("page_number"))
        except (TypeError, ValueError):
            positions = item.get("positions") or []
            if positions and isinstance(positions[0], list) and positions[0]:
                try:
                    return int(positions[0][0])
                except (TypeError, ValueError):
                    return None
            return None

    @staticmethod
    def _item_left(item: dict[str, Any]) -> float:
        return DeepDocPDFParser._float_item_value(item, "x0", 0.0)

    @staticmethod
    def _item_right(item: dict[str, Any]) -> float:
        return DeepDocPDFParser._float_item_value(item, "x1", DeepDocPDFParser._item_left(item))

    @staticmethod
    def _item_top(item: dict[str, Any]) -> float:
        return DeepDocPDFParser._float_item_value(item, "top", 0.0)

    @staticmethod
    def _float_item_value(item: dict[str, Any], key: str, default: float) -> float:
        try:
            return float(item.get(key))
        except (TypeError, ValueError):
            positions = item.get("positions") or []
            if positions and isinstance(positions[0], list):
                index = {"x0": 1, "x1": 2, "top": 3, "bottom": 4}.get(key)
                if index is not None and len(positions[0]) > index:
                    try:
                        return float(positions[0][index])
                    except (TypeError, ValueError):
                        return default
            return default

    @staticmethod
    def _safe_zoomin_for_pdf(path: str | Path) -> int:
        default_zoom = DeepDocPDFParser._int_env("AGENTX_DEEPDOC_ZOOM", 3)
        default_zoom = max(1, default_zoom)
        max_cv_dimension = DeepDocPDFParser._int_env("AGENTX_DEEPDOC_MAX_CV_DIMENSION", 32000)
        if max_cv_dimension <= 0:
            return default_zoom
        try:
            import fitz
        except Exception:
            return default_zoom
        try:
            doc = fitz.open(Path(path))
        except Exception:
            return default_zoom
        try:
            max_page_dimension = max(
                max(float(page.rect.width), float(page.rect.height)) for page in doc
            )
        except Exception:
            return default_zoom
        finally:
            doc.close()
        if max_page_dimension <= 0:
            return default_zoom
        safe_zoom = int(max_cv_dimension // max_page_dimension)
        return max(1, min(default_zoom, safe_zoom))

    @staticmethod
    def _int_env(name: str, default: int) -> int:
        try:
            return int(os.environ.get(name, str(default)))
        except ValueError:
            return default

    def _normalize_raw_item(self, item: dict[str, Any]) -> dict[str, Any]:
        """Normalize DeepDoc boxes into JSON-safe AgentX parser items."""

        normalized = dict(item)
        layout_type = str(normalized.get("layout_type") or "").strip().lower().replace("_", " ")
        if self._looks_like_equation_block(layout_type=layout_type, item=normalized):
            normalized["doc_type_kwd"] = "equation"
            normalized["layout_type"] = "equation"
            metadata = dict(normalized.get("metadata") or {})
            metadata.setdefault("parser.equation_detected", True)
            metadata.setdefault("parser.equation_detection_route", "deepdoc_layout_text_heuristic")
            normalized["metadata"] = metadata
        elif layout_type and not normalized.get("doc_type_kwd"):
            if layout_type == "table":
                normalized["doc_type_kwd"] = "table"
            elif layout_type == "figure":
                normalized["doc_type_kwd"] = "figure"
            elif layout_type == "title":
                normalized["doc_type_kwd"] = "title"
            elif layout_type == "reference":
                normalized["doc_type_kwd"] = "reference"
            else:
                normalized["doc_type_kwd"] = "text"

        if layout_type:
            metadata = dict(normalized.get("metadata") or {})
            metadata.setdefault("parser.layout_label", layout_type)
            normalized["metadata"] = metadata

        text = str(normalized.get("text") or "")
        if normalized.get("doc_type_kwd") == "table" and text.lstrip().lower().startswith("<table"):
            normalized.setdefault("html", text)
            normalized.setdefault("table_html", text)

        image_payload = normalized.pop("image", None)
        doc_type = str(normalized.get("doc_type_kwd") or "").strip().lower()
        is_media_layout = doc_type in {"table", "figure", "image", "equation"} or not text.strip()
        data_url, mime_type = self._image_to_data_url(image_payload) if is_media_layout else (None, "image/png")
        if data_url:
            metadata = dict(normalized.get("metadata") or {})
            metadata["media.data_url"] = data_url
            metadata["media.mime_type"] = mime_type
            metadata["image_data_url"] = data_url
            metadata["image_mime_type"] = mime_type
            metadata.setdefault("parser.image_extraction_route", "deepdoc_box_image")
            normalized["metadata"] = metadata
            normalized.setdefault("image_ref", f"deepdoc-media://{normalized.get('index', 0)}")
            if not normalized.get("doc_type_kwd") or normalized.get("doc_type_kwd") == "text":
                normalized["doc_type_kwd"] = "image"
            if not text.strip():
                normalized["text"] = f"DeepDoc extracted {layout_type or 'image'} block"
        elif image_payload is not None:
            metadata = dict(normalized.get("metadata") or {})
            metadata.setdefault("parser.has_box_image_crop", True)
            normalized["metadata"] = metadata

        return normalized

    @staticmethod
    def _looks_like_equation_block(*, layout_type: str, item: dict[str, Any]) -> bool:
        """Recover equation blocks that DeepDoc may surface as figures.

        the layout recognizer intentionally maps some equation layouts to
        figure for downstream crop handling. AgentX keeps equations as first
        class evidence when the block text is formula-like.
        """

        layoutno = str(item.get("layoutno") or "").strip().lower()
        if layout_type == "equation" or layoutno.startswith("equation"):
            return True
        if layout_type != "figure":
            return False
        text = str(item.get("text") or "").strip()
        if not text:
            return False
        compact = re.sub(r"\s+", "", text)
        if len(compact) < 6:
            return False
        math_symbols = len(re.findall(r"[=+\-*/×÷∑√∫≤≥≈≠±^_\\[\\]{}()|]", compact))
        digit_count = len(re.findall(r"\d", compact))
        alpha_count = len(re.findall(r"[A-Za-z]", compact))
        line_count = len([line for line in text.splitlines() if line.strip()])
        has_matrix_signal = bool(re.search(r"\[[^\]]{3,}\]|\bmatrix\b|\bAX\b|\bMxN\b", text))
        has_equation_number = bool(re.search(r"^\(?\d+\)?$", text.splitlines()[0].strip())) if line_count else False
        if has_matrix_signal:
            return True
        if has_equation_number and math_symbols + digit_count >= 4:
            return True
        return line_count >= 2 and math_symbols >= 3 and digit_count >= 3 and alpha_count <= 40

    @staticmethod
    def _image_to_data_url(image_payload: Any) -> tuple[str | None, str]:
        if image_payload is None:
            return None, "image/png"
        if isinstance(image_payload, str):
            if image_payload.startswith("data:image/"):
                return image_payload, image_payload.split(";", 1)[0].replace("data:", "")
            return None, "image/png"
        if isinstance(image_payload, bytes):
            encoded = base64.b64encode(image_payload).decode("ascii")
            return f"data:image/png;base64,{encoded}", "image/png"
        if hasattr(image_payload, "save"):
            buffer = BytesIO()
            try:
                image_payload.save(buffer, format="PNG")
            except Exception:
                return None, "image/png"
            encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
            return f"data:image/png;base64,{encoded}", "image/png"
        return None, "image/png"

    def _build_parser(self, *, parser_mode: str) -> Any:
        if self.parser_factory is not None:
            return self.parser_factory()
        return self._parser_class(parser_mode=parser_mode)()

    def _parser_class(self, *, parser_mode: str | None = None) -> Any:
        if self.parser_factory is not None:
            return self.parser_factory
        if self.runtime_root.exists():
            root = str(self.runtime_root)
            if root not in sys.path:
                sys.path.insert(0, root)
        self._install_lightweight_settings_shim()
        self._ensure_deepdoc_nltk_data()
        from deepdoc.parser import pdf_parser as deepdoc_pdf_parser

        deepdoc_pdf_parser_class = getattr(deepdoc_pdf_parser, "RAG" + "FlowPdfParser")

        resolved_mode = self._resolve_parser_mode(parser_mode)
        if resolved_mode == "paper":

            class AgentXPaperPdfParser(deepdoc_pdf_parser_class):
                model_species = "paper"

            return AgentXPaperPdfParser
        return deepdoc_pdf_parser_class

    def _resolve_parser_mode(self, parser_mode: str | None = None) -> str:
        mode = (parser_mode or self.parser_mode or "auto").strip().lower()
        if mode in {"paper", "academic", "academic_paper"}:
            return "paper"
        return "default"

    @staticmethod
    def _configure_pillow_limits() -> None:
        try:
            from PIL import Image
        except Exception:
            return
        max_pixels_raw = os.environ.get("AGENTX_DEEPDOC_MAX_IMAGE_PIXELS", "500000000")
        if max_pixels_raw.strip().lower() in {"0", "none", "unlimited"}:
            Image.MAX_IMAGE_PIXELS = None
            return
        try:
            max_pixels = int(max_pixels_raw)
        except ValueError:
            return
        if Image.MAX_IMAGE_PIXELS is None or Image.MAX_IMAGE_PIXELS < max_pixels:
            Image.MAX_IMAGE_PIXELS = max_pixels

    def _ensure_deepdoc_nltk_data(self) -> None:
        if os.environ.get("AGENTX_DEEPDOC_AUTO_DOWNLOAD_NLTK", "1") == "0":
            return
        try:
            import nltk
        except Exception:
            return

        explicit_nltk_dir = os.environ.get("AGENTX_DEEPDOC_NLTK_DATA")
        cache_dir = os.environ.get("AGENTX_DEEPDOC_CACHE_DIR")
        if explicit_nltk_dir:
            data_dir = Path(explicit_nltk_dir)
        else:
            base_cache_dir = (
                Path(cache_dir)
                if cache_dir
                else Path.home() / ".cache" / "agentx" / "deepdoc"
            )
            data_dir = base_cache_dir / "nltk_data"
        data_dir.mkdir(parents=True, exist_ok=True)
        data_path = str(data_dir)
        if data_path not in nltk.data.path:
            nltk.data.path.insert(0, data_path)
        existing_nltk_data = os.environ.get("NLTK_DATA")
        if existing_nltk_data:
            if data_path not in existing_nltk_data.split(os.pathsep):
                os.environ["NLTK_DATA"] = data_path + os.pathsep + existing_nltk_data
        else:
            os.environ["NLTK_DATA"] = data_path

        required_resources = [
            ("punkt", ("tokenizers/punkt",)),
            ("punkt_tab", ("tokenizers/punkt_tab",)),
            ("wordnet", ("corpora/wordnet", "corpora/wordnet.zip")),
        ]
        for resource_name, resource_paths in required_resources:
            found = False
            for resource_path in resource_paths:
                try:
                    nltk.data.find(resource_path)
                    found = True
                    break
                except LookupError:
                    continue
            if not found:
                nltk.download(
                    resource_name,
                    download_dir=data_path,
                    halt_on_error=False,
                    quiet=True,
                )

    @staticmethod
    def _install_lightweight_settings_shim() -> None:
        if "common.settings" in sys.modules:
            return
        settings = types.ModuleType("common.settings")
        settings.PARALLEL_DEVICES = int(os.environ.get("AGENTX_DEEPDOC_PARALLEL_DEVICES", "0"))
        settings.DOC_ENGINE = os.environ.get("AGENTX_DOC_ENGINE", "sqlite").strip()
        settings.DOC_ENGINE_INFINITY = settings.DOC_ENGINE.lower() == "infinity"
        settings.DOC_ENGINE_OCEANBASE = settings.DOC_ENGINE.lower() == "oceanbase"
        sys.modules["common.settings"] = settings

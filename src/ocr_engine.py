"""
Motor OCR basado en RapidOCR (OpenVINO).
Usa OpenVINO como backend para máximo rendimiento en hardware Intel (CPU/iGPU).
"""

import logging
import os
from dataclasses import dataclass

import cv2
import numpy as np

from config import DEFAULT_CONFIG


logger = logging.getLogger(__name__)


def _scale_default():
    """Valor canónico de escala de imagen (fuente de verdad: config.DEFAULT_CONFIG)."""
    return float(DEFAULT_CONFIG["global"].get("image_scale", 0.5))


@dataclass
class DetectedElement:
    """Elemento de texto detectado en pantalla."""
    text: str
    bbox: list  # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
    center_x: float
    center_y: float
    confidence: float
    x: float = 0
    y: float = 0
    w: float = 0
    h: float = 0


class OCREngine:
    """Wrapper de RapidOCR con OpenVINO."""

    def __init__(self, config: dict):
        self.config = config
        self._ocr = None
        # Cache de mejoras de imagen (se recrean en cada scan hoy)
        self._clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        self._sharpen_kernel = np.array([[-1, -1, -1], [-1, 9, -1], [-1, -1, -1]])
        self._dilate_kernel = np.ones((2, 2), np.uint8)

    def initialize(self):
        """
        Inicializa RapidOCR con OpenVINO.
        Soporta múltiples idiomas (v5) y aceleración por hardware.
        """
        from rapidocr_openvino import RapidOCR
        import ctypes
        import sys

        device = self.config.get("openvino_device", "GPU" if self.config.get("use_gpu") else "AUTO" if "openvino_device" not in self.config and "use_gpu" in self.config else "AUTO")
        if "openvino_device" not in self.config and "use_gpu" in self.config:
            device = "GPU" if self.config["use_gpu"] else "CPU"

        lang = self.config.get("ocr_language", "latin")
        lang_map = {
            "latin": ("latin", 5), "japanese": ("chinese", 5), "chinese": ("chinese", 5),
            "korean": ("korean", 5), "cyrillic": ("cyrillic", 5), "thai": ("thai", 5),
            "arabic": ("arabic", 3), "hindi": ("hindi", 3),
        }
        target_folder, ver = lang_map.get(lang, ("latin", 5))
        base_dir = sys._MEIPASS if getattr(sys, "frozen", False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        models_root = os.path.join(base_dir, "models", "v5_ov")
        os.environ.setdefault("OV_CACHE_DIR", os.path.join(base_dir, ".ov_cache"))

        try:
            screen_w = ctypes.windll.user32.GetSystemMetrics(0)
        except Exception:
            screen_w = 1920

        scale_val = float(self.config.get("image_scale", _scale_default()))
        floor = next((f for s, f in ((2.0, 2560), (1.0, 1600), (0.75, 1280)) if scale_val >= s), 960)
        det_limit = int(min(2560, max(floor, screen_w * scale_val)))

        ocr_kwargs: dict = {
            "det_device": device, "rec_device": device, "cls_device": device,
            "use_cls": False, "use_space_char": True,
            "det_db_unclip_ratio": 2.0, "det_limit_side_len": det_limit,
        }
        det_v3 = os.path.join(models_root, "detection_v3", "det.xml")
        if ver == 3 and os.path.exists(det_v3):
            ocr_kwargs["det_model_path"] = det_v3

        rec_model = os.path.join(models_root, target_folder, "rec.xml")
        rec_keys = os.path.join(models_root, target_folder, "dict.txt")
        if os.path.exists(rec_model) and os.path.exists(rec_keys):
            ocr_kwargs["rec_model_path"] = rec_model
            ocr_kwargs["rec_keys_path"] = rec_keys

        try:
            self._ocr = RapidOCR(**ocr_kwargs)
            self._ocr(np.zeros((64, 64, 3), dtype=np.uint8))
            logger.info("RapidOCR inicializado en %s (det_limit=%d)", device, det_limit)
        except Exception as e:
            logger.warning("Error en %s (%s), reintentando en CPU...", device, e)
            ocr_kwargs.update(det_device="CPU", rec_device="CPU", cls_device="CPU")
            self._ocr = RapidOCR(**ocr_kwargs)

    def scan_image(self, image: np.ndarray) -> list[DetectedElement]:
        """
        Ejecuta OCR sobre una imagen y devuelve los elementos detectados.
        """
        if self._ocr is None:
            raise RuntimeError("OCREngine no inicializado. Llamá a initialize() primero.")

        scale_val = self.config.get("image_scale")
        scale_factor = float(scale_val) if scale_val is not None else _scale_default()
        original_h, original_w = image.shape[:2]
        
        if scale_factor != 1.0 and scale_factor > 0:
            new_w, new_h = int(original_w * scale_factor), int(original_h * scale_factor)
            if new_w > 0 and new_h > 0:
                process_image = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
            else:
                process_image = image
        else:
            process_image = image

# ---------------------------------------------------------
        # PIPELINE DE MEJORAS OPTIMIZADO (Zero-Waste)
        # ---------------------------------------------------------
        has_improvements = any([
            self.config.get("use_sharpening", False),
            self.config.get("use_clahe", False),
            self.config.get("use_binarization", False),
            self.config.get("use_dilation", False)
        ])

        if has_improvements:
            # 1. Pasamos a gris de entrada. Trabajar en 1 canal es 300% más rápido.
            if len(process_image.shape) == 3:
                process_image = cv2.cvtColor(process_image, cv2.COLOR_BGR2GRAY)

            # 2. Enfoque (Sharpening)
            if self.config.get("use_sharpening", False):
                process_image = cv2.filter2D(process_image, -1, self._sharpen_kernel)

            # 3. Contraste (CLAHE)
            if self.config.get("use_clahe", False):
                process_image = self._clahe.apply(process_image)

            # 4. Binarización (Blanco y Negro puro)
            if self.config.get("use_binarization", False):
                process_image = cv2.adaptiveThreshold(process_image, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)

            # 5. Engrosar letras (Dilatación)
            if self.config.get("use_dilation", False):
                process_image = cv2.dilate(process_image, self._dilate_kernel, iterations=1)

            # 6. Devolver a 3 canales falsos (RapidOCR exige array 3D)
            if len(process_image.shape) == 2:
                process_image = cv2.cvtColor(process_image, cv2.COLOR_GRAY2BGR)
        # ---------------------------------------------------------

        result, elapse = self._ocr(process_image)
        
        if elapse:
            logger.info("Tiempos OCR (OpenVINO): Det=%.3fs, Rec=%.3fs, Total=%.3fs", 
                        elapse[0] if len(elapse) > 0 else 0,
                        elapse[-1] if len(elapse) > 1 else 0,
                        sum(elapse))

        if not result:
            return []

        elements = []
        conf_val = self.config.get("min_confidence")
        min_confidence = float(conf_val) if conf_val is not None else 0.3
        
        # TOLERANCIA DE FILAS (Píxeles para agrupar en la misma línea)
        row_tolerance = max(1, int(self.config.get("row_tolerance", 20)))

        for detection in result:
            bbox = detection[0]       # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
            text = detection[1].strip() # texto reconocido
            confidence = float(detection[2])  # score de confianza

            if confidence < min_confidence:
                continue
                
            if scale_factor != 1.0 and scale_factor > 0:
                bbox = [[x / scale_factor, y / scale_factor] for x, y in bbox]

            center_x = sum(p[0] for p in bbox) / 4.0
            center_y = sum(p[1] for p in bbox) / 4.0
            
            xs, ys = [p[0] for p in bbox], [p[1] for p in bbox]
            x_min, x_max, y_min, y_max = min(xs), max(xs), min(ys), max(ys)

            elements.append(DetectedElement(
                text=text,
                bbox=bbox,
                center_x=center_x,
                center_y=center_y,
                confidence=confidence,
                x=x_min,
                y=y_min,
                w=x_max - x_min,
                h=y_max - y_min
            ))

        elements.sort(key=lambda e: (round(e.center_y / row_tolerance) * row_tolerance, e.center_x))
        return elements

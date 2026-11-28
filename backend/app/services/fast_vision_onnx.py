import io
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

MODEL_DIR = Path(__file__).resolve().parent.parent / "ml_models"
ONNX_PATH = MODEL_DIR / "pothole_mobilenetv3.onnx"
METRICS_PATH = MODEL_DIR / "model_metrics.json"

_IMAGENET_MEAN = (0.485, 0.456, 0.406)
_IMAGENET_STD = (0.229, 0.224, 0.225)

_lock = threading.Lock()
_session = None
_meta: Optional[Dict[str, Any]] = None


def _get_session():
    global _session, _meta
    if _session is not None:
        return _session, _meta
    with _lock:
        if _session is not None:
            return _session, _meta
        if not ONNX_PATH.exists():
            return None, None
        try:
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 2
            opts.inter_op_num_threads = 1
            _session = ort.InferenceSession(str(ONNX_PATH), sess_options=opts, providers=["CPUExecutionProvider"])
            if METRICS_PATH.exists():
                _meta = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
            else:
                _meta = {}
            return _session, _meta
        except Exception as exc:
            logger.warning("Failed to load ONNX road model: %s", exc)
            return None, None


def get_model_benchmark_info() -> Dict[str, Any]:
    """Return model metadata, validation metrics, and availability without loading raw centroid."""
    _, meta = _get_session()
    if not METRICS_PATH.exists():
        return {"available": False}
    try:
        data = meta or json.loads(METRICS_PATH.read_text(encoding="utf-8"))
        return {
            "available": ONNX_PATH.exists(),
            "model_name": data.get("model_name", "CivicPulse-MobileNetV3-RoadNet"),
            "model_version": data.get("model_version", "2.0.0"),
            "dataset": data.get("dataset"),
            "dataset_counts": data.get("dataset_counts"),
            "onnx_size_mb": data.get("onnx_size_mb"),
            "cpu_inference_ms_avg": data.get("cpu_inference_ms_avg"),
            "validation_metrics": data.get("validation_metrics"),
        }
    except Exception:
        return {"available": ONNX_PATH.exists()}


def _to_nchw_batch(images: List[Image.Image]):
    import numpy as np

    mean = np.array(_IMAGENET_MEAN, dtype=np.float32).reshape(1, 1, 3)
    std = np.array(_IMAGENET_STD, dtype=np.float32).reshape(1, 1, 3)
    tensors = []
    for im in images:
        resized = im.resize((224, 224), Image.Resampling.BILINEAR)
        arr = (np.asarray(resized, dtype=np.float32) / 255.0 - mean) / std
        tensors.append(np.transpose(arr, (2, 0, 1)))
    return np.stack(tensors, axis=0).astype(np.float32)


def _softmax(logits):
    import numpy as np

    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exps = np.exp(shifted)
    return exps / np.sum(exps, axis=-1, keepdims=True)


def predict_road_defect_onnx(image_bytes: bytes) -> Optional[Dict[str, Any]]:
    """
    Run ultra-fast local ONNX MobileNetV3-Small inference + spatial crop localization.
    Returns defect probabilities, road-infrastructure segregation similarity, bounding boxes, and inference latency (ms).
    """
    sess, meta = _get_session()
    if sess is None:
        return None

    try:
        import numpy as np

        img = Image.open(io.BytesIO(image_bytes))
        try:
            img = ImageOps.exif_transpose(img)
        except Exception:
            pass
        rgb = img.convert("RGB")
        w, h = rgb.size

        t0 = time.perf_counter()
        full_batch = _to_nchw_batch([rgb])
        logits, feats = sess.run(None, {"input": full_batch})
        probs = _softmax(logits)[0]
        normal_prob = float(probs[0])
        pothole_prob = float(probs[1])

        # Compute OOD cosine similarity against calibrated Kaggle road centroid
        road_sim = 1.0
        centroid = (meta or {}).get("road_centroid")
        if centroid:
            c_vec = np.asarray(centroid, dtype=np.float32)
            f_vec = feats[0]
            f_norm = f_vec / max(1e-6, float(np.linalg.norm(f_vec)))
            road_sim = float(np.dot(f_norm, c_vec))

        # Spatial 3x2 grid localization in one fast batched ONNX call when pothole signal present
        detected_regions: List[Dict[str, Any]] = []
        if pothole_prob >= 0.35 and w >= 120 and h >= 90:
            grid_boxes: List[Tuple[float, float, float, float]] = [
                (0.0, 0.05, 0.45, 0.55),
                (0.28, 0.05, 0.44, 0.55),
                (0.55, 0.05, 0.45, 0.55),
                (0.0, 0.42, 0.45, 0.55),
                (0.28, 0.42, 0.44, 0.55),
                (0.55, 0.42, 0.45, 0.55),
            ]
            crops = []
            for gx, gy, gw, gh in grid_boxes:
                crop_box = (int(gx * w), int(gy * h), int((gx + gw) * w), int((gy + gh) * h))
                crops.append(rgb.crop(crop_box))
            crop_batch = _to_nchw_batch(crops)
            crop_logits, _ = sess.run(None, {"input": crop_batch})
            crop_probs = _softmax(crop_logits)[:, 1]
            for (gx, gy, gw, gh), cp in zip(grid_boxes, crop_probs):
                cp_val = float(cp)
                if cp_val >= 0.52:
                    detected_regions.append({
                        "label": "pothole_cnn_detection",
                        "confidence": round(cp_val, 2),
                        "bbox": [round(gx, 3), round(gy, 3), round(gw, 3), round(gh, 3)],
                    })
            detected_regions.sort(key=lambda r: r["confidence"], reverse=True)
            detected_regions = detected_regions[:3]

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return {
            "pothole_probability": round(pothole_prob, 4),
            "normal_road_probability": round(normal_prob, 4),
            "road_embedding_similarity": round(road_sim, 4),
            "detected_regions": detected_regions,
            "inference_ms": latency_ms,
            "model_name": (meta or {}).get("model_name", "CivicPulse-MobileNetV3-RoadNet"),
            "model_version": (meta or {}).get("model_version", "2.0.0"),
        }
    except Exception as exc:
        logger.warning("ONNX road inference failed: %s", exc)
        return None

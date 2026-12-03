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
    """Return model metadata, validation metrics, and availability without loading raw centroids."""
    _, meta = _get_session()
    if not METRICS_PATH.exists():
        return {"available": False}
    try:
        data = meta or json.loads(METRICS_PATH.read_text(encoding="utf-8"))
        return {
            "available": ONNX_PATH.exists(),
            "model_name": data.get("model_name", "CivicPulse-MobileNetV3-RoadNet"),
            "model_version": data.get("model_version", "4.0.0"),
            "backbone": data.get("backbone", "MobileNetV3-Large"),
            "classes": data.get("classes", ["normal_road", "pothole", "road_damage", "garbage_dumping", "non_road"]),
            "dataset": data.get("dataset"),
            "dataset_counts": data.get("dataset_counts"),
            "train_samples": data.get("train_samples"),
            "val_samples": data.get("val_samples"),
            "train_class_distribution": data.get("train_class_distribution"),
            "val_class_distribution": data.get("val_class_distribution"),
            "training_seconds_cpu": data.get("training_seconds_cpu"),
            "onnx_size_mb": data.get("onnx_size_mb"),
            "cpu_inference_ms_avg": data.get("cpu_inference_ms_avg"),
            "validation_metrics": data.get("validation_metrics"),
            "ood_road_sim_p02": data.get("ood_road_sim_p02"),
            "ood_road_sim_min": data.get("ood_road_sim_min"),
            "non_road_sim_to_road_p95": data.get("non_road_sim_to_road_p95"),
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
    Run ultra-fast local ONNX MobileNetV3 inference + spatial crop localization.
    Supports 5-class (normal_road, pothole, road_damage, garbage_dumping, non_road),
    4-class, and legacy 2-class weights.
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

        n_cls = len(probs)
        normal_prob = float(probs[0])
        pothole_prob = float(probs[1])
        road_damage_prob = float(probs[2]) if n_cls >= 4 else 0.0
        garbage_prob = float(probs[3]) if n_cls >= 5 else 0.0
        non_road_prob = float(probs[4]) if n_cls >= 5 else (float(probs[3]) if n_cls == 4 else 0.0)

        # Compute cosine similarities against calibrated Road and Non-Road centroids
        f_vec = feats[0]
        f_norm = f_vec / max(1e-6, float(np.linalg.norm(f_vec)))

        road_sim = 1.0
        road_centroid = (meta or {}).get("road_centroid")
        if road_centroid:
            c_vec = np.asarray(road_centroid, dtype=np.float32)
            road_sim = float(np.dot(f_norm, c_vec))

        non_road_sim = 0.0
        non_road_centroid = (meta or {}).get("non_road_centroid")
        if non_road_centroid:
            nr_vec = np.asarray(non_road_centroid, dtype=np.float32)
            non_road_sim = float(np.dot(f_norm, nr_vec))

        is_garbage_pred = (n_cls >= 5) and (garbage_prob >= 0.45) and (
            garbage_prob >= max(pothole_prob, road_damage_prob, normal_prob)
        )
        if n_cls >= 4 and non_road_centroid:
            is_road_infra = (non_road_prob < 0.42) and (road_sim >= 0.16) and (non_road_sim <= road_sim + 0.06)
        else:
            is_road_infra = road_sim >= 0.18

        classes = (meta or {}).get("classes") or (
            ["normal_road", "pothole", "road_damage", "garbage_dumping", "non_road"]
            if n_cls >= 5
            else (["normal_road", "pothole", "road_damage", "non_road"] if n_cls == 4 else ["normal_road", "pothole"])
        )
        predicted_class = classes[int(np.argmax(probs))]

        # Spatial 3x2 grid localization in one fast batched ONNX call for potholes, cracks, or garbage heaps
        detected_regions: List[Dict[str, Any]] = []
        issue_signal = pothole_prob + road_damage_prob + garbage_prob
        if (is_road_infra or is_garbage_pred) and issue_signal >= 0.32 and w >= 120 and h >= 90:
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
            crop_probs = _softmax(crop_logits)
            for idx_box, (gx, gy, gw, gh) in enumerate(grid_boxes):
                cp_val = float(crop_probs[idx_box, 1])
                cd_val = float(crop_probs[idx_box, 2]) if n_cls >= 4 else 0.0
                cg_val = float(crop_probs[idx_box, 3]) if n_cls >= 5 else 0.0
                cnr_val = float(crop_probs[idx_box, 4]) if n_cls >= 5 else (float(crop_probs[idx_box, 3]) if n_cls == 4 else 0.0)
                if cnr_val >= 0.45:
                    continue
                if cg_val >= 0.48 and cg_val >= max(cp_val, cd_val):
                    detected_regions.append({
                        "label": "garbage_cnn_detection",
                        "confidence": round(cg_val, 2),
                        "bbox": [round(gx, 3), round(gy, 3), round(gw, 3), round(gh, 3)],
                    })
                elif cp_val >= 0.46 and cp_val >= cd_val:
                    detected_regions.append({
                        "label": "pothole_cnn_detection",
                        "confidence": round(cp_val, 2),
                        "bbox": [round(gx, 3), round(gy, 3), round(gw, 3), round(gh, 3)],
                    })
                elif cd_val >= 0.46:
                    detected_regions.append({
                        "label": "road_damage_cnn_detection",
                        "confidence": round(cd_val, 2),
                        "bbox": [round(gx, 3), round(gy, 3), round(gw, 3), round(gh, 3)],
                    })
            detected_regions.sort(key=lambda r: r["confidence"], reverse=True)
            detected_regions = detected_regions[:3]

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return {
            "pothole_probability": round(pothole_prob, 4),
            "normal_road_probability": round(normal_prob, 4),
            "road_damage_probability": round(road_damage_prob, 4),
            "garbage_probability": round(garbage_prob, 4),
            "non_road_probability": round(non_road_prob, 4),
            "road_embedding_similarity": round(road_sim, 4),
            "non_road_embedding_similarity": round(non_road_sim, 4),
            "is_road_infrastructure": is_road_infra,
            "is_garbage_detected": is_garbage_pred,
            "predicted_class": predicted_class,
            "detected_regions": detected_regions,
            "inference_ms": latency_ms,
            "model_name": (meta or {}).get("model_name", "CivicPulse-MobileNetV3-RoadNet"),
            "model_version": (meta or {}).get("model_version", "4.0.0"),
        }
    except Exception as exc:
        logger.warning("ONNX road inference failed: %s", exc)
        return None

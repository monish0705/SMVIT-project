import base64
import io
import json
import logging
from typing import Any, Dict, List, Optional
import httpx
from PIL import Image, ImageOps
from app.core.config import settings

logger = logging.getLogger(__name__)

OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"


def _encode_image_data_uri(image_bytes: bytes, max_dim: int = 1024) -> str:
    """Normalize EXIF orientation, resize for fast API transport, and encode as JPEG data URI."""
    img = Image.open(io.BytesIO(image_bytes))
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass

    if img.mode in ("RGBA", "LA", "P"):
        canvas = Image.new("RGB", img.size, (255, 255, 255))
        if img.mode == "P":
            img = img.convert("RGBA")
        if "A" in img.mode:
            canvas.paste(img, mask=img.split()[-1])
        else:
            canvas.paste(img)
        img = canvas
    elif img.mode != "RGB":
        img = img.convert("RGB")

    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


async def analyze_road_image_with_openai(
    image_bytes: bytes,
    description: str = "",
    cv_metrics: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Use OpenAI Vision API (gpt-4o-mini / gpt-4o) to:
    1. Segregate valid road/pavement infrastructure images from non-road or spam uploads.
    2. Classify defect category, fine-grained sub-type, pavement material, hazards, and severity.
    3. Estimate normalized bounding boxes [x, y, w, h] for visible defects.
    """
    api_key = (settings.OPENAI_API_KEY or "").strip()
    if not api_key:
        return None

    data_uri = _encode_image_data_uri(image_bytes)
    system_prompt = (
        "You are a senior municipal road-infrastructure computer vision inspector for Bengaluru, India. "
        "Analyze the photograph objectively for two purposes: "
        "(1) SEGREGATION: determine whether the photograph shows real outdoor road/pavement/street infrastructure "
        "or is an unrelated/non-road/spam image (e.g., indoor scene, selfie, screenshot, document, animal, blank image). "
        "(2) CLASSIFICATION: if it shows road infrastructure, classify the primary surface defect, sub-type, pavement type, "
        "visible severity, image quality, hazards, and approximate normalized bounding boxes [x, y, w, h] (values 0.0 to 1.0). "
        "Never invent unobservable depth in centimeters; report only what is visually verifiable. "
        "Return ONLY valid JSON."
    )

    user_prompt = (
        f"Deterministic pixel metrics: {json.dumps(cv_metrics or {})}.\n"
        f"Reporter notes: {description or 'None provided'}.\n\n"
        "Return JSON matching this exact schema:\n"
        "{\n"
        '  "is_road_infrastructure": true,\n'
        '  "segregation_label": "road_infrastructure" | "non_road_scene" | "unclear_obstructed",\n'
        '  "category": "pothole" | "road_crack" | "surface_damage" | "manhole_depression" | "drainage_defect" | "garbage_dumping" | "water_leak" | "streetlight_damage" | "other",\n'
        '  "sub_type": "deep_pothole" | "shallow_pothole" | "alligator_crack" | "longitudinal_crack" | "transverse_crack" | "edge_drop_off" | "raveling_surface" | "sunken_manhole" | "waterlogged_drain" | "intact_road" | "non_road_object",\n'
        '  "pavement_type": "asphalt" | "concrete" | "paver_block" | "unpaved" | "unknown",\n'
        '  "visible_severity": "high" | "medium" | "low",\n'
        '  "image_quality": "good" | "adequate" | "poor_lighting" | "blurry" | "low_resolution",\n'
        '  "hazard_flags": ["water_pooling", "two_wheeler_hazard", "traffic_lane_obstruction", "pedestrian_risk"],\n'
        '  "detected_regions": [{"label": "pothole_cavity", "confidence": 0.9, "bbox": [0.25, 0.35, 0.3, 0.25]}],\n'
        '  "visual_evidence": "Concise factual visual assessment of the photograph.",\n'
        '  "uncertainties": ["specific visual ambiguities such as shadows, glare, water reflection, or occlusion"],\n'
        '  "confidence_score": 0.85\n'
        "}"
    )

    payload = {
        "model": settings.OPENAI_MODEL or "gpt-4o-mini",
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
        "max_tokens": 700,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": data_uri, "detail": "high"}},
                ],
            },
        ],
    }

    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                OPENAI_CHAT_URL,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
            )
        if resp.status_code != 200:
            logger.warning("OpenAI Vision returned %s: %s", resp.status_code, resp.text[:200])
            return None
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        return parsed
    except Exception as exc:
        logger.warning("OpenAI Vision analysis error: %s", exc)
        return None


async def compare_repair_with_openai(
    before_bytes: Optional[bytes],
    after_bytes: bytes,
) -> Optional[Dict[str, Any]]:
    """Use OpenAI Vision to compare BEFORE defect photo and AFTER repair photo."""
    api_key = (settings.OPENAI_API_KEY or "").strip()
    if not api_key or not before_bytes:
        return None

    before_uri = _encode_image_data_uri(before_bytes, max_dim=768)
    after_uri = _encode_image_data_uri(after_bytes, max_dim=768)

    prompt = (
        "Compare Image 1 (reported road defect BEFORE) and Image 2 (claimed repair AFTER). "
        "Evaluate if Image 2 shows the same road corridor and whether the defect is properly patched. "
        "Return ONLY valid JSON with this schema:\n"
        "{\n"
        '  "same_location_likely": true,\n'
        '  "repair_quality": "permanent_hot_mix" | "temporary_patch" | "incomplete_or_unrepaired" | "different_location",\n'
        '  "defect_resolved_visually": true,\n'
        '  "summary": "Factual comparison of before and after surface condition."\n'
        "}"
    )

    payload = {
        "model": settings.OPENAI_MODEL or "gpt-4o-mini",
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
        "max_tokens": 400,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": before_uri, "detail": "low"}},
                    {"type": "image_url", "image_url": {"url": after_uri, "detail": "high"}},
                ],
            }
        ],
    }

    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                OPENAI_CHAT_URL,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
            )
        if resp.status_code != 200:
            logger.warning("OpenAI repair comparison returned %s: %s", resp.status_code, resp.text[:200])
            return None
        content = resp.json()["choices"][0]["message"]["content"]
        return json.loads(content)
    except Exception as exc:
        logger.warning("OpenAI repair comparison error: %s", exc)
        return None


async def test_openai_connection() -> Dict[str, Any]:
    """Verify configured OPENAI_API_KEY connectivity against OpenAI API."""
    api_key = (settings.OPENAI_API_KEY or "").strip()
    if not api_key:
        return {"ok": False, "detail": "OPENAI_API_KEY is not configured in backend environment."}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
        if resp.status_code == 200:
            return {"ok": True, "model": settings.OPENAI_MODEL, "detail": "OpenAI API key verified successfully."}
        return {"ok": False, "detail": f"OpenAI API returned HTTP {resp.status_code}."}
    except Exception as exc:
        return {"ok": False, "detail": f"Connection check failed: {exc}"}

import asyncio
import io
import json
import uuid
from PIL import Image, ImageDraw


def _make_sample_pothole_jpeg() -> bytes:
    from pathlib import Path

    fixture = Path(__file__).resolve().parent / "fixtures" / "sample_pothole.jpg"
    if fixture.exists():
        return fixture.read_bytes()
    img = Image.new("RGB", (640, 480), (92, 96, 104))
    draw = ImageDraw.Draw(img)
    draw.ellipse([210, 150, 430, 330], fill=(14, 17, 22))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def test_health_check(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "healthy"


def test_auth_login(client):
    res = client.post(
        "/api/auth/login",
        json={"email": "admin@civicpulse.ai", "password": "Admin@CivicPulse2026!"},
    )
    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert data["role"] == "admin"


def test_real_intake_cost_estimate_and_repeat_failure(client):
    # 1. Submit initial real-style road photo
    jpg = _make_sample_pothole_jpeg()
    rep = client.post(
        "/api/reports",
        files={"image": ("road_1.jpg", jpg, "image/jpeg")},
        data={
            "capture_mode": "camera",
            "device_latitude": "12.9716",
            "device_longitude": "77.5946",
            "device_accuracy_m": "10.0",
            "description": "Deep pothole near MG Road junction",
        },
    )
    assert rep.status_code == 200, rep.text
    rep_json = rep.json()
    inc_id = rep_json["incident_id"]

    # 2. Verify detail endpoint returns cost estimate & incident metrics
    det = client.get(f"/api/incidents/{inc_id}")
    assert det.status_code == 200
    detail = det.json()
    assert detail["repair_cost_estimate"] is not None
    assert detail["repair_cost_estimate"]["estimated_cost_inr_min"] > 0
    assert detail["is_repeat_failure"] is False

    # 3. Verify list, stats, analytics, and copilot work on live DB records
    lst = client.get("/api/incidents")
    assert lst.status_code == 200 and len(lst.json()) >= 1

    st = client.get("/api/incidents/stats")
    assert st.status_code == 200 and st.json()["total_incidents"] >= 1

    mp = client.get("/api/incidents/map")
    assert mp.status_code == 200 and len(mp.json()) >= 1

    an = client.get("/api/incidents/analytics")
    assert an.status_code == 200
    an_json = an.json()
    assert "repeat_failure_count" in an_json
    assert "divisions" in an_json

    cop = client.post("/api/assistant/chat", json={"query": "Which five incidents need inspection first?"})
    assert cop.status_code == 200
    assert len(cop.json()["tools_executed"]) > 0

    # 4. Close first incident and report a repeat failure at exact same coordinates
    op_tok = client.post(
        "/api/auth/login",
        json={"email": "operator@civicpulse.ai", "password": "Operator@CivicPulse2026!"},
    ).json()["access_token"]
    # Move through valid resolution states -> close
    client.post(
        f"/api/incidents/{inc_id}/review",
        headers={"Authorization": f"Bearer {op_tok}"},
        json={"decision": "verify_field", "reason": "Confirmed on site"},
    )
    r1 = client.post(
        f"/api/incidents/{inc_id}/resolution-evidence",
        headers={"Authorization": f"Bearer {op_tok}"},
        files={"image": ("after.jpg", _make_sample_pothole_jpeg(), "image/jpeg")},
        data={"notes": "Patched"},
    )
    assert r1.status_code == 200, r1.text
    # Re-submitting another repair photo must not crash on duplicate REP-REPAIR observation_number
    r2 = client.post(
        f"/api/incidents/{inc_id}/resolution-evidence",
        headers={"Authorization": f"Bearer {op_tok}"},
        files={"image": ("after2.jpg", _make_sample_pothole_jpeg(), "image/jpeg")},
        data={"notes": "Updated repair photo"},
    )
    assert r2.status_code == 200, r2.text
    cl = client.post(
        f"/api/incidents/{inc_id}/verify-resolution",
        headers={"Authorization": f"Bearer {op_tok}"},
        data={"decision": "verify_and_close", "reason": "Verified repair"},
    )
    assert cl.status_code == 200, cl.text

    # Submit repeat failure at same coordinates -> should flag is_repeat_failure = True
    rep2 = client.post(
        "/api/reports",
        files={"image": ("repeat.jpg", jpg, "image/jpeg")},
        data={
            "capture_mode": "camera",
            "device_latitude": "12.9716",
            "device_longitude": "77.5946",
            "device_accuracy_m": "8.0",
            "description": "Patched pothole reopened within weeks",
        },
    )
    assert rep2.status_code == 200
    det2 = client.get(f"/api/incidents/{rep2.json()['incident_id']}").json()
    assert det2["is_repeat_failure"] is True
    assert det2["previous_incident_id"] == inc_id


    # 5. Multi-problem civic intake (e.g., garbage_dumping & water_leak) is accepted and generates tailored solution
    civic_img = Image.new("RGB", (600, 400), (140, 120, 95))
    c_buf = io.BytesIO()
    civic_img.save(c_buf, format="JPEG")
    garb = client.post(
        "/api/reports",
        files={"image": ("garbage.jpg", c_buf.getvalue(), "image/jpeg")},
        data={
            "capture_mode": "gallery",
            "selected_category": "garbage_dumping",
            "description": "Large overflowing garbage pile blocking footpath near market",
        },
    )
    assert garb.status_code == 200, garb.text
    g_json = garb.json()
    assert g_json["category"] == "garbage_dumping"
    g_det = client.get(f"/api/incidents/{g_json['incident_id']}").json()
    assert "waste" in g_det["repair_cost_estimate"]["repair_method"].lower()


def test_reverse_geocode_api(client):
    res = client.post("/api/location/reverse-geocode", json={"latitude": 12.9716, "longitude": 77.5946})
    assert res.status_code == 200
    assert "readable_address" in res.json()


def test_cv_image_analysis_and_before_after_comparison():
    from app.services.image_analysis import compute_cv_image_analysis
    from app.services.resolution_comparator import compare_before_after_repair

    before_bytes = _make_sample_pothole_jpeg()
    cv = compute_cv_image_analysis(before_bytes, "")
    assert cv["category"] == "pothole"
    assert len(cv["detected_regions"]) >= 1
    assert cv["vision_metrics"]["cavity_area_pct"] > 0

    img_after = Image.new("RGB", (640, 480), (108, 112, 118))
    buf_after = io.BytesIO()
    img_after.save(buf_after, format="JPEG", quality=92)
    comp = compare_before_after_repair(before_bytes, buf_after.getvalue())
    assert comp["compared"] is True
    assert comp["after_cavity_pct"] < comp["before_cavity_pct"]
    assert comp["requires_human_approval"] is True


def test_fast_onnx_road_classifier_and_segregation():
    from app.services.fast_vision_onnx import get_model_benchmark_info
    from app.services.image_analysis import analyze_defect_image

    info = get_model_benchmark_info()
    assert info["available"] is True
    assert info["validation_metrics"]["accuracy"] >= 0.90

    # Non-road high-color synthetic image should be segregated (low road embedding similarity)
    im = Image.new("RGB", (600, 400), (245, 210, 220))
    d = ImageDraw.Draw(im)
    d.rectangle([50, 50, 550, 350], fill=(255, 255, 255))
    d.rectangle([80, 80, 250, 180], fill=(20, 140, 220))
    b = io.BytesIO()
    im.save(b, format="JPEG")
    res = asyncio.run(analyze_defect_image(b.getvalue(), ""))
    assert res["analysis_source"] == "kaggle_mobilenetv3_onnx + cv_metrics"
    assert res["vision_metrics"]["inference_ms"] < 250.0
    assert res["vision_metrics"]["is_road_infrastructure"] is False
    assert res["vision_metrics"]["segregation_label"] == "non_road_scene"


def test_openai_vision_optional_segregation(monkeypatch):
    from app.core.config import settings
    from app.services.image_analysis import analyze_defect_image

    img = Image.new("RGB", (640, 480), (70, 75, 82))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")

    class MockResponse:
        status_code = 200

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "is_road_infrastructure": False,
                                    "segregation_label": "non_road_scene",
                                    "category": "other",
                                    "sub_type": "non_road_object",
                                    "pavement_type": "unknown",
                                    "visible_severity": "low",
                                    "image_quality": "good",
                                    "hazard_flags": [],
                                    "detected_regions": [],
                                    "visual_evidence": "Indoor photo unrelated to road infrastructure.",
                                    "uncertainties": ["Non-road upload segregated for triage."],
                                    "confidence_score": 0.94,
                                }
                            )
                        }
                    }
                ]
            }

    class MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            return MockResponse()

    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-mock-key")
    monkeypatch.setattr("httpx.AsyncClient", MockAsyncClient)

    result = asyncio.run(analyze_defect_image(buf.getvalue(), "test upload"))
    assert result["analysis_source"] == "openai_vision + cv_metrics"
    assert result["category"] == "other"
    assert result["vision_metrics"]["is_road_infrastructure"] is False


def test_citizen_registration_and_settings_status(client):
    unique_email = f"citizen_{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/api/auth/register",
        json={
            "email": unique_email,
            "full_name": "Karthik N",
            "password": "StrongPassword123",
            "organization": "Indiranagar Ward",
        },
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    assert reg.json()["role"] == "citizen"

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == unique_email

    st = client.get("/api/settings/status")
    assert st.status_code == 200
    st_json = st.json()
    assert st_json["onnx_model_benchmark"]["available"] is True
    assert "synthetic_demo_incidents" in st_json
    assert "real_incidents" in st_json

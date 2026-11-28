import uuid
from app.services.risk_calculator import calculate_incident_risk
from app.services.state_machine import transition_incident_status
from app.models.incident import Incident
from app.core.database import SessionLocal


def test_risk_formula_calculation():
    risk = calculate_incident_risk(
        category="pothole",
        visible_severity="high",
        address_or_location_name="Outer Ring Road, Bellandur",
        user_description="Deep water filled hole causing accidents",
    )
    assert 75.0 <= risk["risk_score"] <= 100.0
    assert "breakdown" in risk
    assert risk["breakdown"]["severity_score"] >= 80.0
    assert risk["breakdown"]["emergency_escalation"] is True


def test_valid_and_invalid_state_transitions():
    db = SessionLocal()
    try:
        inc = Incident(
            incident_number=f"TEST-{uuid.uuid4().hex[:6].upper()}",
            title="Test Transition Incident",
            category="pothole",
            current_status="candidate",
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)

        # Invalid transition + insufficient role: citizen cannot close candidate directly
        ok, _ = transition_incident_status(
            db=db,
            incident=inc,
            new_status="closed",
            actor="Citizen Contributor",
            actor_role="citizen",
            reason="Trying to self close",
        )
        assert ok is False

        # Valid transition with authorized role
        ok2, _ = transition_incident_status(
            db=db,
            incident=inc,
            new_status="field_verified",
            actor="Field Inspector",
            actor_role="field_inspector",
            reason="Verified on site",
        )
        assert ok2 is True
        assert inc.current_status == "field_verified"

        db.delete(inc)
        db.commit()
    finally:
        db.close()

from typing import Any, Dict, Optional


def estimate_repair_scope_and_cost(
    category: str,
    visible_severity: str,
    defect_area_pct: Optional[float] = None,
    pavement_type: str = "asphalt",
    address: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Estimate approximate road defect footprint, repair method, bituminous/material quantities,
    crew sizing, and indicative municipal repair cost (INR) for work order budgeting.
    Note: Engineering field survey confirms final measurement before contractor billing.
    """
    cat = (category or "surface_damage").lower()
    sev = (visible_severity or "medium").lower()
    area_pct = float(defect_area_pct) if defect_area_pct is not None else (18.0 if sev == "high" else (9.0 if sev == "medium" else 3.5))

    # Map normalized frame coverage & severity to indicative road surface footprint (sq meters)
    base_sqm = 0.45 if sev == "low" else (1.35 if sev == "medium" else 3.20)
    scale = max(0.7, min(2.2, area_pct / 12.0)) if area_pct > 0 else 1.0
    estimated_area_sqm = round(base_sqm * scale, 2)

    is_arterial = any(
        kw in (address or "").lower()
        for kw in ["outer ring road", "orr", "bellary", "hosur", "whitefield", "hebbal", "mg road", "silk board", "marathahalli"]
    )
    traffic_factor = 1.15 if is_arterial else 1.0

    if cat == "pothole":
        if sev == "high" or estimated_area_sqm >= 2.2:
            method = "Full-Depth WMM Sub-Base + 50mm Hot-Mix Bituminous Concrete"
            depth_mm = 75
            crew_size = 5
            est_hours = 4.0
            unit_rate = 1850
        elif sev == "medium":
            method = "Tack Coat + 40mm Hot-Mix Bituminous Patch & Roller Compaction"
            depth_mm = 50
            crew_size = 4
            est_hours = 2.5
            unit_rate = 1450
        else:
            method = "Cold-Mix Ready Patch & Edge Seal"
            depth_mm = 30
            crew_size = 2
            est_hours = 1.0
            unit_rate = 950
    elif cat == "road_crack":
        method = "Compressed-Air Crack Cleaning + Polymer-Modified Bitumen Crack Sealing"
        depth_mm = 20
        crew_size = 3
        est_hours = 2.0
        unit_rate = 780
    elif cat == "manhole_depression":
        method = "RCC Manhole Frame Resetting + M30 Concrete Haunch + Asphalt Ring Patch"
        depth_mm = 110
        crew_size = 4
        est_hours = 4.5
        unit_rate = 2600
    elif cat == "drainage_defect":
        method = "Silt Desilting + Stormwater Grate Replacement & Edge Concrete Repair"
        depth_mm = 80
        crew_size = 4
        est_hours = 3.5
        unit_rate = 2100
    elif cat == "garbage_dumping":
        method = "BBMP Mechanized Waste Clearance, Tipping Compactor Haul & Disinfectant Sanitization"
        depth_mm = 25
        crew_size = 4 if sev == "high" else 3
        est_hours = 2.5 if sev == "high" else 1.5
        unit_rate = 950
    elif cat == "water_leak":
        method = "BWSSB Main/Valve Isolation, Pipe Joint Sealing, Dewatering & Trench Backfill"
        depth_mm = 90
        crew_size = 4
        est_hours = 4.0 if sev == "high" else 2.5
        unit_rate = 2400
    elif cat == "streetlight_damage":
        method = "BESCOM / BBMP Aerial Bucket Inspection, LED Luminaire / Pole Wiring & Signage Restoration"
        depth_mm = 40
        crew_size = 2
        est_hours = 2.0
        unit_rate = 1650
    else:
        method = "Surface Milling + 30mm Bituminous Seal Coat" if pavement_type == "asphalt" else "Civic Site Inspection & Targeted Remediation"
        depth_mm = 35
        crew_size = 3
        est_hours = 2.5
        unit_rate = 1200

    # Material estimation: asphalt density ~2.35 tonnes/m^3 => kg = area_sqm * (depth_mm/1000) * 2350
    volume_m3 = estimated_area_sqm * (depth_mm / 1000.0)
    asphalt_or_concrete_kg = round(max(25.0, volume_m3 * 2350.0), 1)
    tack_coat_liters = round(max(1.5, estimated_area_sqm * 0.45), 1)

    material_and_labor = (estimated_area_sqm * unit_rate * traffic_factor) + (1800 if is_arterial else 900)
    cost_min = int(round((material_and_labor * 0.88) / 100.0) * 100)
    cost_max = int(round((material_and_labor * 1.18) / 100.0) * 100)

    return {
        "estimated_area_sqm": estimated_area_sqm,
        "recommended_depth_mm": depth_mm,
        "repair_method": method,
        "asphalt_or_concrete_kg": asphalt_or_concrete_kg,
        "tack_coat_liters": tack_coat_liters,
        "crew_size": crew_size,
        "estimated_duration_hours": est_hours,
        "estimated_cost_inr_min": cost_min,
        "estimated_cost_inr_max": cost_max,
        "currency": "INR",
        "arterial_traffic_control_included": is_arterial,
    }

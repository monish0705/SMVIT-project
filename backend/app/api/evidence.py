import base64
import os
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy.orm import Session
from app.api.deps import get_db
from app.models.evidence_asset import EvidenceAsset

router = APIRouter(prefix="/evidence", tags=["Evidence Assets"])

_CACHE_HEADERS = {"Cache-Control": "public, max-age=31536000, immutable"}


def _serve_asset_path(path: str | None, media_type: str = "image/jpeg"):
    if not path:
        return None
    if path.startswith("http://") or path.startswith("https://"):
        return RedirectResponse(url=path, status_code=307)
    if os.path.exists(path):
        return FileResponse(path=path, media_type=media_type, filename=os.path.basename(path), headers=_CACHE_HEADERS)
    return None


def _serve_inline_b64(b64_str: str | None):
    if not b64_str:
        return None
    try:
        raw = base64.b64decode(b64_str)
        return Response(content=raw, media_type="image/jpeg", headers=_CACHE_HEADERS)
    except Exception:
        return None


@router.get("/{asset_id}/original")
def get_original_evidence_image(asset_id: str, db: Session = Depends(get_db)):
    """Retrieve original intake photograph (disk, cloud URL, or DB-backed fallback)."""
    asset = db.query(EvidenceAsset).filter(EvidenceAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Original evidence asset not found.")
    for candidate in (
        _serve_asset_path(asset.original_path, asset.mime_type or "image/jpeg"),
        _serve_inline_b64(getattr(asset, "inline_annotated_b64", None)),
        _serve_inline_b64(getattr(asset, "inline_thumbnail_b64", None)),
    ):
        if candidate is not None:
            return candidate
    raise HTTPException(status_code=404, detail="Original evidence asset not found.")


@router.get("/{asset_id}/annotated")
def get_annotated_geoproof_image(asset_id: str, db: Session = Depends(get_db)):
    """Retrieve GeoProof watermarked derivative photograph."""
    asset = db.query(EvidenceAsset).filter(EvidenceAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Annotated GeoProof asset not found.")
    for candidate in (
        _serve_asset_path(asset.annotated_path, "image/jpeg"),
        _serve_inline_b64(getattr(asset, "inline_annotated_b64", None)),
        _serve_asset_path(asset.original_path, asset.mime_type or "image/jpeg"),
        _serve_inline_b64(getattr(asset, "inline_thumbnail_b64", None)),
    ):
        if candidate is not None:
            return candidate
    raise HTTPException(status_code=404, detail="Annotated GeoProof asset not found.")


@router.get("/{asset_id}/thumbnail")
def get_thumbnail_image(asset_id: str, db: Session = Depends(get_db)):
    """Retrieve fast thumbnail for cards and map popups."""
    asset = db.query(EvidenceAsset).filter(EvidenceAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found.")
    for candidate in (
        _serve_asset_path(asset.thumbnail_path, "image/jpeg"),
        _serve_inline_b64(getattr(asset, "inline_thumbnail_b64", None)),
        _serve_asset_path(asset.annotated_path, "image/jpeg"),
        _serve_inline_b64(getattr(asset, "inline_annotated_b64", None)),
        _serve_asset_path(asset.original_path, asset.mime_type or "image/jpeg"),
    ):
        if candidate is not None:
            return candidate
    raise HTTPException(status_code=404, detail="Image file unavailable.")

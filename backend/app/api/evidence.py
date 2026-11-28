import os
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session
from app.api.deps import get_db
from app.models.evidence_asset import EvidenceAsset

router = APIRouter(prefix="/evidence", tags=["Evidence Assets"])


def _serve_asset_path(path: str | None, media_type: str = "image/jpeg"):
    if not path:
        return None
    if path.startswith("http://") or path.startswith("https://"):
        return RedirectResponse(url=path, status_code=307)
    if os.path.exists(path):
        return FileResponse(path=path, media_type=media_type, filename=os.path.basename(path))
    return None


@router.get("/{asset_id}/original")
def get_original_evidence_image(asset_id: str, db: Session = Depends(get_db)):
    """Retrieve original unmodified intake photograph."""
    asset = db.query(EvidenceAsset).filter(EvidenceAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Original evidence asset not found.")
    resp = _serve_asset_path(asset.original_path, asset.mime_type or "image/jpeg")
    if resp is None:
        raise HTTPException(status_code=404, detail="Original evidence asset not found.")
    return resp


@router.get("/{asset_id}/annotated")
def get_annotated_geoproof_image(asset_id: str, db: Session = Depends(get_db)):
    """Retrieve GeoProof watermarked derivative photograph."""
    asset = db.query(EvidenceAsset).filter(EvidenceAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Annotated GeoProof asset not found.")
    resp = _serve_asset_path(asset.annotated_path, "image/jpeg")
    if resp is not None:
        return resp
    fallback = _serve_asset_path(asset.original_path, asset.mime_type or "image/jpeg")
    if fallback is not None:
        return fallback
    raise HTTPException(status_code=404, detail="Annotated GeoProof asset not found.")


@router.get("/{asset_id}/thumbnail")
def get_thumbnail_image(asset_id: str, db: Session = Depends(get_db)):
    """Retrieve fast thumbnail for cards and map popups."""
    asset = db.query(EvidenceAsset).filter(EvidenceAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found.")
    for path, mime in [
        (asset.thumbnail_path, "image/jpeg"),
        (asset.annotated_path, "image/jpeg"),
        (asset.original_path, asset.mime_type or "image/jpeg"),
    ]:
        resp = _serve_asset_path(path, mime)
        if resp is not None:
            return resp
    raise HTTPException(status_code=404, detail="Image file unavailable.")

"""Serves the NASA APOD plugin's local copies of its pictures (see
app.plugins.nasa_apod.plugin for why it keeps them)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.auth import get_current_user
from app.plugins.nasa_apod.plugin import IMAGE_NAME_PATTERN, image_dir

router = APIRouter(prefix="/api/nasa_apod", tags=["nasa_apod"], dependencies=[Depends(get_current_user)])


@router.get("/images/{name}")
async def get_image(name: str):
    # The pattern only allows "<date>-<hash>.<ext>", so a name can never
    # point outside the image directory.
    if not IMAGE_NAME_PATTERN.fullmatch(name):
        raise HTTPException(status_code=404, detail="Image not found")
    path = image_dir() / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Image not found")
    # A name is the picture's date plus a hash of its source, so its bytes
    # never change.
    return FileResponse(path, headers={"Cache-Control": "private, max-age=604800, immutable"})

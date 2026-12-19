import mimetypes
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select

from ..core.config import get_settings
from ..core.deps import Ctx, require
from ..core.errors import BusinessError, NotFound
from ..models import Attachment
from .common import to_dict

router = APIRouter(prefix="/attachments", tags=["Documentos adjuntos"])
MAX_SIZE = 15 * 1024 * 1024
ALLOWED = {".pdf", ".png", ".jpg", ".jpeg", ".xlsx", ".xls", ".docx", ".doc", ".csv", ".txt", ".xml", ".zip"}
MODELS = {"JournalEntry", "Invoice", "Payment", "Partner", "FixedAsset", "BankStatement", "Budget", "ReturnOrder", "TreasuryMove"}


@router.get("")
def list_attachments(res_model: str, res_id: int, ctx: Ctx = Depends(require("dashboard.read"))):
    rows = ctx.db.scalars(select(Attachment).where(Attachment.company_id == ctx.company_id, Attachment.res_model == res_model,
                                                   Attachment.res_id == res_id).order_by(Attachment.id.desc()))
    return [to_dict(a, exclude={"storage_path", "content"}) for a in rows]


@router.post("")
def upload(res_model: str = Form(...), res_id: int = Form(...), description: str | None = Form(None), file: UploadFile = File(...),
           ctx: Ctx = Depends(require("attachments.write"))):
    if res_model not in MODELS:
        raise BusinessError("Tipo de documento no admite adjuntos")
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise BusinessError(f"Extensión no permitida ({ext}). Permitidas: {', '.join(sorted(ALLOWED))}")
    content = file.file.read()
    if len(content) > MAX_SIZE:
        raise BusinessError("El archivo supera 15 MB")
    folder = get_settings().storage_dir / str(ctx.company_id) / res_model
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}{ext}"
    path.write_bytes(content)
    a = Attachment(company_id=ctx.company_id, res_model=res_model, res_id=res_id, filename=Path(file.filename).name,
                   mime_type=file.content_type or mimetypes.guess_type(file.filename)[0], size=len(content),
                   storage_path=str(path), content=content, description=description, uploaded_by=ctx.user.id)
    ctx.db.add(a)
    ctx.db.commit()
    return to_dict(a, exclude={"storage_path", "content"})


def _att(ctx, aid) -> Attachment:
    a = ctx.db.get(Attachment, aid)
    if not a or a.company_id != ctx.company_id:
        raise NotFound("Adjunto")
    return a


@router.get("/{aid}/download")
def download(aid: int, ctx: Ctx = Depends(require("dashboard.read"))):
    a = _att(ctx, aid)
    if not Path(a.storage_path).exists():
        if a.content is None:
            raise NotFound("Archivo")
        from urllib.parse import quote
        return Response(a.content, media_type=a.mime_type or "application/octet-stream",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(a.filename)}"})
    return FileResponse(a.storage_path, media_type=a.mime_type or "application/octet-stream", filename=a.filename)


@router.delete("/{aid}")
def delete(aid: int, ctx: Ctx = Depends(require("attachments.write"))):
    a = _att(ctx, aid)
    Path(a.storage_path).unlink(missing_ok=True)
    ctx.db.delete(a)
    ctx.db.commit()
    return {"ok": True}

"""Documentos: carpetas, documentos con historial de versiones, firmas internas y acceso a los adjuntos contables."""
import hashlib
import mimetypes
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, or_, select

from ..core import audit
from ..core.deps import Ctx, require
from ..core.errors import BusinessError, Forbidden, NotFound
from ..models import Attachment, DocFolder, Document, DocumentSignature, DocumentVersion, User
from ..services.notify import notify
from .attachments import ALLOWED, MAX_SIZE
from .common import to_dict

router = APIRouter(prefix="/documents", tags=["Documentos"])
STATE_LABELS = {"draft": "En edición", "to_sign": "En firma", "signed": "Firmado", "rejected": "Rechazado", "archived": "Archivado"}


def _folder(ctx: Ctx, fid) -> DocFolder:
    f = ctx.db.get(DocFolder, fid)
    if not f or f.company_id != ctx.company_id:
        raise NotFound("Carpeta")
    return f


def _doc(ctx: Ctx, did) -> Document:
    d = ctx.db.get(Document, did)
    if not d or d.company_id != ctx.company_id:
        raise NotFound("Documento")
    return d


def _users(ctx: Ctx) -> dict[int, str]:
    return {u.id: u.full_name for u in ctx.db.scalars(select(User))}


def _doc_dict(ctx: Ctx, d: Document, full=False, names=None) -> dict:
    names = names or _users(ctx)
    cur = d.versions[-1] if d.versions else None
    out = to_dict(d, state_label=STATE_LABELS.get(d.state, d.state), owner_name=names.get(d.owner_id),
                  filename=cur.filename if cur else None, size=cur.size if cur else None, mime_type=cur.mime_type if cur else None,
                  sha256=cur.sha256 if cur else None,
                  signatures_pending=sum(1 for s in d.signatures if s.state == "pending"),
                  signatures_done=sum(1 for s in d.signatures if s.state == "signed"),
                  awaiting_me=any(s.state == "pending" and s.user_id == ctx.user.id for s in d.signatures))
    if full:
        out["versions"] = [to_dict(v, exclude={"content"}, uploaded_by_name=names.get(v.uploaded_by)) for v in reversed(d.versions)]
        out["signatures"] = [to_dict(s, user_name=names.get(s.user_id), requested_by_name=names.get(s.requested_by)) for s in d.signatures]
    return out


def _read_upload(file: UploadFile) -> tuple[bytes, str, str]:
    name = Path(file.filename or "archivo").name
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED:
        raise BusinessError(f"Extensión no permitida ({ext}). Permitidas: {', '.join(sorted(ALLOWED))}")
    content = file.file.read()
    if not content:
        raise BusinessError("El archivo está vacío")
    if len(content) > MAX_SIZE:
        raise BusinessError("El archivo supera 15 MB")
    return content, name, file.content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"


def add_version(ctx_db, cid: int, d: Document, content: bytes, filename: str, mime: str, user_id=None, note=None) -> DocumentVersion:
    d.current_version = (d.current_version or 0) + 1
    v = DocumentVersion(company_id=cid, version=d.current_version, filename=filename, mime_type=mime, size=len(content),
                        sha256=hashlib.sha256(content).hexdigest(), content=content, note=note, uploaded_by=user_id)
    d.versions.append(v)
    ctx_db.flush()
    return v


# ------------------------------------------------------------------ carpetas
class FolderIn(BaseModel):
    name: str
    parent_id: int | None = None
    description: str | None = None


@router.get("/folders")
def folders(ctx: Ctx = Depends(require("documents.read"))):
    counts = dict(ctx.db.execute(select(Document.folder_id, func.count()).where(Document.company_id == ctx.company_id,
                                                                                Document.state != "archived").group_by(Document.folder_id)).all())
    rows = ctx.db.scalars(select(DocFolder).where(DocFolder.company_id == ctx.company_id).order_by(DocFolder.name))
    return {"folders": [to_dict(f, count=counts.get(f.id, 0)) for f in rows], "unfiled": counts.get(None, 0),
            "attachments": ctx.db.scalar(select(func.count()).select_from(Attachment).where(Attachment.company_id == ctx.company_id))}


@router.post("/folders")
def create_folder(data: FolderIn, ctx: Ctx = Depends(require("documents.write"))):
    if not data.name.strip():
        raise BusinessError("Indique el nombre de la carpeta")
    if data.parent_id:
        _folder(ctx, data.parent_id)
    f = DocFolder(company_id=ctx.company_id, name=data.name.strip(), parent_id=data.parent_id, description=data.description)
    ctx.db.add(f)
    ctx.db.commit()
    return to_dict(f)


@router.put("/folders/{fid}")
def update_folder(fid: int, data: FolderIn, ctx: Ctx = Depends(require("documents.write"))):
    f = _folder(ctx, fid)
    if data.parent_id:
        p = _folder(ctx, data.parent_id)
        while p:  # evita ciclos
            if p.id == f.id:
                raise BusinessError("Una carpeta no puede quedar dentro de sí misma")
            p = ctx.db.get(DocFolder, p.parent_id) if p.parent_id else None
    f.name, f.parent_id, f.description = data.name.strip() or f.name, data.parent_id, data.description
    ctx.db.commit()
    return to_dict(f)


@router.delete("/folders/{fid}")
def delete_folder(fid: int, ctx: Ctx = Depends(require("documents.write"))):
    f = _folder(ctx, fid)
    if ctx.db.scalar(select(func.count()).select_from(Document).where(Document.folder_id == f.id)) or \
            ctx.db.scalar(select(func.count()).select_from(DocFolder).where(DocFolder.parent_id == f.id)):
        raise BusinessError("La carpeta no está vacía: mueva o archive sus documentos y subcarpetas primero")
    ctx.db.delete(f)
    ctx.db.commit()
    return {"ok": True}


@router.get("/members")
def members(ctx: Ctx = Depends(require("documents.read"))):
    """Usuarios activos de la empresa que pueden ser firmantes."""
    from ..models import UserCompany
    out = []
    for uc in ctx.db.scalars(select(UserCompany).where(UserCompany.company_id == ctx.company_id)):
        u = ctx.db.get(User, uc.user_id)
        if u and u.active:
            out.append({"id": u.id, "full_name": u.full_name, "email": u.email, "role": uc.role.name})
    return sorted(out, key=lambda x: x["full_name"])


# ------------------------------------------------------------------ documentos
@router.get("")
def list_documents(folder_id: int | None = None, q: str | None = None, state: str | None = None, tag: str | None = None,
                   unfiled: bool = False, mine_to_sign: bool = False, ctx: Ctx = Depends(require("documents.read"))):
    s = select(Document).where(Document.company_id == ctx.company_id)
    if folder_id:
        s = s.where(Document.folder_id == folder_id)
    elif unfiled:
        s = s.where(Document.folder_id.is_(None))
    if state:
        s = s.where(Document.state == state)
    elif not mine_to_sign:
        s = s.where(Document.state != "archived")
    if q:
        like = f"%{q.lower()}%"
        s = s.where(or_(func.lower(Document.name).like(like), func.lower(func.coalesce(Document.description, "")).like(like)))
    if mine_to_sign:
        s = s.where(Document.id.in_(select(DocumentSignature.document_id).where(DocumentSignature.user_id == ctx.user.id,
                                                                                DocumentSignature.state == "pending")))
    names = _users(ctx)
    rows = [_doc_dict(ctx, d, names=names) for d in ctx.db.scalars(s.order_by(Document.updated_at.desc()))]
    if tag:
        rows = [r for r in rows if tag in (r["tags"] or [])]
    return rows


@router.post("")
def upload_document(file: UploadFile = File(...), name: str | None = Form(None), folder_id: int | None = Form(None),
                    description: str | None = Form(None), tags: str | None = Form(None), ctx: Ctx = Depends(require("documents.write"))):
    content, fname, mime = _read_upload(file)
    if folder_id:
        _folder(ctx, folder_id)
    d = Document(company_id=ctx.company_id, folder_id=folder_id, name=(name or Path(fname).stem).strip()[:200], description=description,
                 tags=[t.strip() for t in (tags or "").split(",") if t.strip()], owner_id=ctx.user.id)
    ctx.db.add(d)
    ctx.db.flush()
    add_version(ctx.db, ctx.company_id, d, content, fname, mime, ctx.user.id, "Versión inicial")
    audit.log(ctx.db, "create", "Document", d.id, f"Documento «{d.name}» cargado ({fname})")
    ctx.db.commit()
    return _doc_dict(ctx, d, full=True)


@router.get("/{did}")
def get_document(did: int, ctx: Ctx = Depends(require("documents.read"))):
    return _doc_dict(ctx, _doc(ctx, did), full=True)


class DocIn(BaseModel):
    name: str
    folder_id: int | None = None
    description: str | None = None
    tags: list[str] = []


@router.put("/{did}")
def update_document(did: int, data: DocIn, ctx: Ctx = Depends(require("documents.write"))):
    d = _doc(ctx, did)
    if data.folder_id:
        _folder(ctx, data.folder_id)
    d.name, d.folder_id, d.description = data.name.strip() or d.name, data.folder_id, data.description
    d.tags = [t.strip() for t in data.tags if t.strip()]
    ctx.db.commit()
    return _doc_dict(ctx, d, full=True)


@router.post("/{did}/versions")
def new_version(did: int, file: UploadFile = File(...), note: str | None = Form(None), ctx: Ctx = Depends(require("documents.write"))):
    d = _doc(ctx, did)
    if d.state in ("signed", "archived"):
        raise BusinessError("El documento está firmado o archivado: no admite nuevas versiones (cree un documento nuevo)")
    content, fname, mime = _read_upload(file)
    v = add_version(ctx.db, ctx.company_id, d, content, fname, mime, ctx.user.id, note)
    # una nueva versión invalida las firmas pendientes de la versión anterior
    for s in d.signatures:
        if s.state == "pending":
            s.version = v.version
    if d.state == "rejected":
        d.state = "draft"
    audit.log(ctx.db, "update", "Document", d.id, f"Nueva versión v{v.version} de «{d.name}»")
    ctx.db.commit()
    return _doc_dict(ctx, d, full=True)


@router.get("/{did}/download")
def download(did: int, version: int | None = None, inline: bool = False, ctx: Ctx = Depends(require("documents.read"))):
    d = _doc(ctx, did)
    v = next((x for x in d.versions if x.version == (version or d.current_version)), None)
    if not v:
        raise NotFound("Versión")
    disp = "inline" if inline else "attachment"
    return Response(v.content, media_type=v.mime_type or "application/octet-stream",
                    headers={"Content-Disposition": f"{disp}; filename*=UTF-8''{quote(v.filename)}"})


class SignRequest(BaseModel):
    user_ids: list[int]
    message: str | None = None


@router.post("/{did}/request-signatures")
def request_signatures(did: int, data: SignRequest, ctx: Ctx = Depends(require("documents.write"))):
    d = _doc(ctx, did)
    if d.state in ("signed", "archived"):
        raise BusinessError("El documento ya está firmado o archivado")
    if not data.user_ids:
        raise BusinessError("Seleccione al menos un firmante")
    from ..models import UserCompany
    members = set(ctx.db.scalars(select(UserCompany.user_id).where(UserCompany.company_id == ctx.company_id)))
    existing = {s.user_id for s in d.signatures if s.state == "pending"}
    added = []
    for uid in dict.fromkeys(data.user_ids):
        if uid not in members:
            raise BusinessError("Un firmante no pertenece a la empresa")
        if uid in existing:
            continue
        d.signatures.append(DocumentSignature(company_id=ctx.company_id, user_id=uid, version=d.current_version, requested_by=ctx.user.id))
        added.append(uid)
    d.state = "to_sign"
    ctx.db.flush()
    if added:
        notify(ctx.db, ctx.company_id, added, f"Firma solicitada: {d.name}", data.message or f"{ctx.user.full_name} le pidió firmar el documento.",
               f"/documentos?doc={d.id}", "info")
    audit.log(ctx.db, "update", "Document", d.id, f"Firmas solicitadas para «{d.name}» ({len(added)})")
    ctx.db.commit()
    return _doc_dict(ctx, d, full=True)


class SignIn(BaseModel):
    approve: bool = True
    comment: str | None = None


@router.post("/{did}/sign")
def sign(did: int, data: SignIn, request: Request, ctx: Ctx = Depends(require("documents.read"))):
    d = _doc(ctx, did)
    s = next((x for x in d.signatures if x.user_id == ctx.user.id and x.state == "pending"), None)
    if not s:
        raise Forbidden("No tiene una firma pendiente en este documento")
    v = next(x for x in d.versions if x.version == d.current_version)
    s.version, s.sha256 = v.version, v.sha256
    s.state = "signed" if data.approve else "rejected"
    s.signed_at = datetime.now(timezone.utc)
    s.ip = request.client.host if request.client else None
    s.comment = data.comment
    if not data.approve:
        d.state = "rejected"
    elif all(x.state == "signed" for x in d.signatures):
        d.state = "signed"
    ctx.db.flush()
    if d.owner_id and d.owner_id != ctx.user.id:
        notify(ctx.db, ctx.company_id, [d.owner_id], f"{ctx.user.full_name} {'firmó' if data.approve else 'rechazó'}: {d.name}",
               data.comment, f"/documentos?doc={d.id}", "success" if data.approve else "warning")
    audit.log(ctx.db, "sign" if data.approve else "reject", "Document", d.id,
              f"«{d.name}» v{v.version} {'firmado' if data.approve else 'rechazado'} por {ctx.user.email} (SHA-256 {v.sha256[:12]}…)")
    ctx.db.commit()
    return _doc_dict(ctx, d, full=True)


@router.post("/{did}/archive")
def archive(did: int, ctx: Ctx = Depends(require("documents.write"))):
    d = _doc(ctx, did)
    d.state = "archived" if d.state != "archived" else ("signed" if d.signatures and all(s.state == "signed" for s in d.signatures) else "draft")
    ctx.db.commit()
    return _doc_dict(ctx, d, full=True)


@router.delete("/{did}")
def delete_document(did: int, ctx: Ctx = Depends(require("documents.write"))):
    d = _doc(ctx, did)
    if any(s.state == "signed" for s in d.signatures):
        raise BusinessError("Un documento con firmas no se elimina: archívelo para conservar la evidencia")
    audit.log(ctx.db, "delete", "Document", d.id, f"Documento «{d.name}» eliminado")
    ctx.db.delete(d)
    ctx.db.commit()
    return {"ok": True}


@router.get("/attachments/all")
def all_attachments(q: str | None = None, ctx: Ctx = Depends(require("documents.read"))):
    """Adjuntos cargados en registros contables (facturas, asientos, activos…), en un solo lugar."""
    s = select(Attachment).where(Attachment.company_id == ctx.company_id)
    if q:
        s = s.where(func.lower(Attachment.filename).like(f"%{q.lower()}%"))
    return [to_dict(a, exclude={"storage_path", "content"}) for a in ctx.db.scalars(s.order_by(Attachment.id.desc()).limit(500))]

import { AlertTriangle } from "lucide-react";
import { useEffect, useSyncExternalStore } from "react";
import { Modal } from "../components/ui";

/** Protección de cambios sin guardar: los formularios declaran si tienen cambios pendientes y la navegación interna
 *  (flecha de retroceso, portal, menús) pide confirmación antes de salir. Recargar o cerrar la pestaña usa el aviso del navegador. */
let dirty = false;
let pending: null | (() => void) = null;
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());

export function useUnsaved(isDirty: boolean) {
  useEffect(() => {
    dirty = isDirty;
    return () => { dirty = false; };
  }, [isDirty]);
  useEffect(() => {
    if (!isDirty) return;
    const h = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [isDirty]);
}

export const hasUnsaved = () => dirty;

/** Ejecuta la navegación o, si hay cambios sin guardar, pide confirmación primero. */
export function requestLeave(go: () => void) {
  if (!dirty) return go();
  pending = go;
  emit();
}

export const clearUnsaved = () => { dirty = false; };

export function LeaveGuard() {
  const open = useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => pending);
  const close = () => { pending = null; emit(); };
  return (
    <Modal open={!!open} onClose={close} title="Cambios sin guardar" size="sm"
      footer={<>
        <button className="btn-secondary" onClick={close}>Seguir editando</button>
        <button className="btn-danger" onClick={() => { const go = pending; dirty = false; pending = null; emit(); go?.(); }}>Salir sin guardar</button>
      </>}>
      <div className="flex gap-3 text-sm"><AlertTriangle className="shrink-0 text-amber-500" size={20} />
        <p>Hay cambios en esta pantalla que todavía no se han guardado. Si sale ahora se perderán.</p></div>
    </Modal>
  );
}

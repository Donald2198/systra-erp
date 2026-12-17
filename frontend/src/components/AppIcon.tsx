import { ui } from "../lib/apps";

/** Icono de aplicación SyStra: mosaico redondeado con degradado propio, brillo superior y glifo blanco. */
export default function AppIcon({ code, size = 64, muted = false }: { code: string; size?: number; muted?: boolean }) {
  const u = ui(code);
  const Icon = u.icon;
  return (
    <span
      className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden text-white ${muted ? "grayscale-[85%] opacity-60" : ""}`}
      style={{ width: size, height: size, borderRadius: size * 0.28, background: `linear-gradient(135deg, ${u.from} 0%, ${u.to} 100%)`,
               boxShadow: muted ? "none" : `0 ${size * 0.12}px ${size * 0.3}px -${size * 0.12}px ${u.from}aa, inset 0 1px 0 rgba(255,255,255,.35)` }}
      aria-hidden
    >
      {/* brillo diagonal y forma de marca */}
      <span className="pointer-events-none absolute -right-1/4 -top-1/3 h-3/4 w-3/4 rounded-full bg-white/20 blur-[1px]" />
      <span className="pointer-events-none absolute -bottom-1/3 -left-1/4 h-2/3 w-2/3 rounded-full bg-black/10" />
      <Icon size={size * 0.48} strokeWidth={1.9} className="relative drop-shadow-[0_1px_1px_rgba(0,0,0,.25)]" />
    </span>
  );
}

import type { ProjectStatus } from "@/lib/api";

const LABELS: Record<ProjectStatus, string> = {
  brouillon: "Brouillon",
  en_production: "En production",
  a_valider: "À valider",
  pret: "Prêt",
  publie: "Publié",
  echec: "Échec",
};

/** L'état est encodé par la forme autant que par la couleur : le point reste lisible sans elle. */
const TONES: Record<ProjectStatus, { dot: string; text: string }> = {
  brouillon: { dot: "bg-[var(--color-state-idle)]", text: "text-[var(--color-muted)]" },
  en_production: {
    dot: "bg-[var(--color-state-running)] animate-pulse",
    text: "text-[var(--color-state-running)]",
  },
  a_valider: {
    dot: "bg-[var(--color-state-running)]",
    text: "text-[var(--color-state-running)]",
  },
  pret: { dot: "bg-[var(--color-state-done)]", text: "text-[var(--color-state-done)]" },
  publie: {
    dot: "bg-[var(--color-state-done)] ring-2 ring-[var(--color-accent-soft)]",
    text: "text-[var(--color-state-done)]",
  },
  echec: { dot: "bg-[var(--color-state-failed)]", text: "text-[var(--color-state-failed)]" },
};

export function StatusPill({ status }: { status: ProjectStatus }) {
  const tone = TONES[status];
  return (
    <span className={`inline-flex items-center gap-2 text-xs font-medium ${tone.text}`}>
      <span className={`size-2 shrink-0 rounded-full ${tone.dot}`} aria-hidden="true" />
      {LABELS[status]}
    </span>
  );
}

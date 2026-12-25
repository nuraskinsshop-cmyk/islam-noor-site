"use client";

import type { Job, JobStatus } from "@/lib/api";

const STAGE_LABELS: Record<string, string> = {
  idee: "Idée",
  script: "Script",
  sources: "Sources",
  controle: "Contrôle",
  voix: "Voix off",
  alignement: "Sous-titres",
  visuels: "Visuels",
  montage: "Montage",
  rendu: "Rendu",
  publication: "Publication",
};

/**
 * L'état est porté par la forme autant que par la couleur : un daltonien
 * distingue « terminé » de « échec » sans compter sur la teinte.
 */
const STATUS_MARK: Record<JobStatus, { mark: string; color: string; label: string }> = {
  en_attente: { mark: "○", color: "var(--color-muted)", label: "en attente" },
  en_cours: { mark: "◐", color: "var(--color-state-running)", label: "en cours" },
  termine: { mark: "✓", color: "var(--color-state-done)", label: "terminé" },
  echec: { mark: "✕", color: "var(--color-state-failed)", label: "échec" },
  annule: { mark: "–", color: "var(--color-muted)", label: "annulé" },
};

export function JobProgress({ job, onRetry }: { job: Job; onRetry?: () => void }) {
  const percent = Math.round(job.progress * 100);

  return (
    <section className="flex flex-col gap-4" aria-label="Progression de la production">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-medium">Production</h2>
        {job.status === "echec" && onRetry ? (
          <button
            type="button"
            onClick={onRetry}
            className="rounded-md border border-[var(--color-border)] px-3 py-2 text-sm transition-colors hover:bg-[var(--color-surface)]"
          >
            Reprendre
          </button>
        ) : null}
      </div>

      <div className="flex flex-col gap-2">
        <div
          role="progressbar"
          aria-valuenow={percent}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Avancement"
          className="h-2 overflow-hidden rounded-full bg-[var(--color-border)]"
        >
          <div
            className="h-full rounded-full transition-[width] duration-500"
            style={{
              width: `${percent}%`,
              background:
                job.status === "echec"
                  ? "var(--color-state-failed)"
                  : "var(--color-accent)",
            }}
          />
        </div>
        <p className="flex flex-wrap gap-3 text-xs text-[var(--color-muted)]">
          <span className="tabular-nums">{percent} %</span>
          <span>{STATUS_MARK[job.status].label}</span>
          {job.attempt > 1 ? (
            <span className="tabular-nums">tentative {job.attempt}</span>
          ) : null}
        </p>
      </div>

      {job.error ? (
        <pre
          role="alert"
          className="whitespace-pre-wrap rounded-md border border-[var(--color-state-failed)] bg-[var(--color-surface)] p-4 text-sm text-[var(--color-state-failed)]"
        >
          {job.error}
        </pre>
      ) : null}

      <ol className="flex flex-col gap-px overflow-hidden rounded-lg border border-[var(--color-border)] bg-[var(--color-border)]">
        {job.steps.map((step) => {
          const mark = STATUS_MARK[step.status];
          return (
            <li
              key={step.stage}
              className="flex flex-wrap items-baseline gap-3 bg-[var(--color-surface)] px-4 py-3 text-sm"
            >
              <span aria-hidden style={{ color: mark.color }} className="w-4">
                {mark.mark}
              </span>
              <span className="min-w-28 font-medium">
                {STAGE_LABELS[step.stage] ?? step.stage}
              </span>
              <span className="sr-only">{mark.label}</span>
              <span className="min-w-0 flex-1 text-xs text-[var(--color-muted)]">
                {step.error ?? step.detail ?? ""}
              </span>
              {step.duration_seconds !== null ? (
                <span className="tabular-nums text-xs text-[var(--color-muted)]">
                  {step.duration_seconds.toFixed(1)}s
                </span>
              ) : null}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

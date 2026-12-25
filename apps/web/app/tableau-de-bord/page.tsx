"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { StatusPill } from "@/components/status-pill";
import { ApiError, auth, projects, type Project, type User } from "@/lib/api";

const IDEA_MIN_LENGTH = 10;

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("fr-FR", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export default function TableauDeBordPage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [items, setItems] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [idea, setIdea] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    try {
      const [profile, page] = await Promise.all([auth.me(), projects.list()]);
      setUser(profile);
      setItems(page.items);
      setError(null);
    } catch (caught) {
      if (caught instanceof ApiError && caught.isUnauthenticated) {
        router.replace("/connexion");
        return;
      }
      setError(caught instanceof ApiError ? caught.message : "Chargement impossible.");
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleCreate(event: React.FormEvent) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const created = await projects.create({ idea: idea.trim() });
      setItems((current) => [created, ...current]);
      setIdea("");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Création impossible.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(id: string) {
    const previous = items;
    setItems((current) => current.filter((item) => item.id !== id));
    try {
      await projects.remove(id);
    } catch {
      setItems(previous);
      setError("Suppression impossible. Le projet a été rétabli.");
    }
  }

  async function handleLogout() {
    await auth.logout().catch(() => undefined);
    router.replace("/connexion");
  }

  if (loading) {
    return (
      <main className="mx-auto max-w-5xl px-6 py-20">
        <p className="text-sm text-[var(--color-muted)]">Chargement…</p>
      </main>
    );
  }

  const ideaTooShort = idea.trim().length > 0 && idea.trim().length < IDEA_MIN_LENGTH;

  return (
    <main className="mx-auto flex max-w-5xl flex-col gap-10 px-6 py-12">
      <header className="flex flex-wrap items-baseline justify-between gap-4 border-b border-[var(--color-border)] pb-6">
        <div className="flex flex-col gap-1">
          <h1 className="text-2xl font-semibold">Mes vidéos</h1>
          {user ? (
            <p className="text-sm text-[var(--color-muted)]">
              {user.display_name} ·{" "}
              <span className="tabular-nums">{user.quota_remaining}</span> vidéo
              {user.quota_remaining > 1 ? "s" : ""} restante
              {user.quota_remaining > 1 ? "s" : ""} ce mois-ci
            </p>
          ) : null}
        </div>
        <div className="flex items-center gap-2">
        <a
          href="/bibliotheque"
          className="rounded-md border border-[var(--color-border)] px-3 py-2 text-sm transition-colors hover:bg-[var(--color-surface)]"
        >
          Sources
        </a>
        <a
          href="/reglages"
          className="rounded-md border border-[var(--color-border)] px-3 py-2 text-sm transition-colors hover:bg-[var(--color-surface)]"
        >
          Réglages
        </a>
        <button
          type="button"
          onClick={handleLogout}
          className="rounded-md border border-[var(--color-border)] px-3 py-2 text-sm transition-colors hover:bg-[var(--color-surface)]"
        >
          Se déconnecter
        </button>
        </div>
      </header>

      <form onSubmit={handleCreate} className="flex flex-col gap-3">
        <label htmlFor="idea" className="text-sm font-medium">
          Nouvelle vidéo
        </label>
        <div className="flex flex-col gap-3 sm:flex-row">
          <input
            id="idea"
            value={idea}
            onChange={(event) => setIdea(event.target.value)}
            placeholder="Explique la patience dans l'épreuve"
            aria-describedby="idea-hint"
            className="flex-1 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-sm"
          />
          <button
            type="submit"
            disabled={submitting || idea.trim().length < IDEA_MIN_LENGTH}
            className="rounded-md bg-[var(--color-accent)] px-5 py-3 text-sm font-medium text-white transition-opacity hover:opacity-90 disabled:opacity-40"
          >
            {submitting ? "Création…" : "Créer"}
          </button>
        </div>
        <p id="idea-hint" className="text-xs text-[var(--color-muted)]">
          {ideaTooShort
            ? `Décrivez l'idée en ${IDEA_MIN_LENGTH} caractères au minimum.`
            : "Une phrase suffit. Le script et les sources seront générés à l'étape suivante."}
        </p>
      </form>

      {error ? (
        <p
          role="alert"
          className="rounded-md border border-[var(--color-state-failed)] px-4 py-3 text-sm text-[var(--color-state-failed)]"
        >
          {error}
        </p>
      ) : null}

      {items.length === 0 ? (
        <p className="rounded-md border border-dashed border-[var(--color-border)] px-6 py-12 text-center text-sm text-[var(--color-muted)]">
          Aucune vidéo pour l&apos;instant. Écrivez une idée ci-dessus pour commencer.
        </p>
      ) : (
        <ul className="flex flex-col gap-px overflow-hidden rounded-lg border border-[var(--color-border)] bg-[var(--color-border)]">
          {items.map((project) => (
            <li
              key={project.id}
              className="relative flex flex-wrap items-center justify-between gap-4 bg-[var(--color-surface)] px-5 py-4"
            >
              <div className="flex min-w-0 flex-col gap-1">
                {/* Lien étiré : la carte entière est la cible tactile, sans
                    imbriquer le bouton Supprimer dans un lien. */}
                <a
                  href={`/projet/${project.id}`}
                  className="truncate font-medium after:absolute after:inset-0 after:content-[''] hover:text-[var(--color-accent)] hover:underline"
                >
                  {project.title}
                </a>
                <span className="flex items-center gap-3 text-xs text-[var(--color-muted)]">
                  <StatusPill status={project.status} />
                  <span className="tabular-nums">{project.video_format}</span>
                  <span className="tabular-nums">{project.target_duration_seconds} s</span>
                  <span className="tabular-nums">{formatDate(project.created_at)}</span>
                </span>
              </div>
              <button
                type="button"
                onClick={() => handleDelete(project.id)}
                className="relative z-10 rounded-md border border-[var(--color-border)] px-3 py-2.5 text-xs transition-colors hover:border-[var(--color-state-failed)] hover:text-[var(--color-state-failed)]"
              >
                Supprimer
              </button>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}

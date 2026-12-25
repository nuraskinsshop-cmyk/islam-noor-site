"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { ApiError, sources, type Source } from "@/lib/api";

// Taille d'une page de résultats : assez pour parcourir, assez peu
// pour que la liste reste légère sur un téléphone.
const PAR_PAGE = 20;

const THEME_LABELS: Record<string, string> = {
  patience: "Patience",
  gratitude: "Gratitude",
  priere: "Prière",
  charite: "Charité",
  repentir: "Repentir",
  confiance: "Confiance",
  crainte: "Crainte",
  esperance: "Espérance",
  famille: "Famille",
  savoir: "Savoir",
  justice: "Justice",
  humilite: "Humilité",
  verite: "Vérité",
  epreuve: "Épreuve",
  mort: "Mort",
  au_dela: "Au-delà",
  unicite: "Unicité",
  bonte: "Bonté",
};

function themeLabel(theme: string): string {
  return THEME_LABELS[theme] ?? theme;
}

export default function BibliothequePage() {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [theme, setTheme] = useState<string | null>(null);
  const [themes, setThemes] = useState<string[]>([]);
  const [items, setItems] = useState<Source[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    sources
      .themes()
      .then(({ themes: list }) => setThemes(list))
      .catch(() => undefined);
  }, []);

  const run = useCallback(async () => {
    setLoading(true);
    try {
      const page = await sources.search({
        q: query || undefined,
        theme: theme ?? undefined,
        limit: PAR_PAGE,
      });
      setItems(page.items);
      setTotal(page.total);
      setError(null);
    } catch (caught) {
      if (caught instanceof ApiError && caught.isUnauthenticated) {
        router.replace("/connexion");
        return;
      }
      setError(caught instanceof ApiError ? caught.message : "Recherche impossible.");
    } finally {
      setLoading(false);
    }
  }, [query, theme, router]);

  // Page suivante : on ajoute à la liste au lieu de la remplacer, pour
  // ne pas perdre la position de lecture.
  const loadMore = useCallback(async () => {
    setLoadingMore(true);
    try {
      const page = await sources.search({
        q: query || undefined,
        theme: theme ?? undefined,
        limit: PAR_PAGE,
        offset: items.length,
      });
      setItems((actuels) => [...actuels, ...page.items]);
      setTotal(page.total);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Chargement impossible.");
    } finally {
      setLoadingMore(false);
    }
  }, [query, theme, items.length]);

  // Recherche differee : on n'interroge pas le serveur a chaque frappe.
  useEffect(() => {
    const timer = setTimeout(() => void run(), 250);
    return () => clearTimeout(timer);
  }, [run]);

  return (
    <main className="mx-auto flex max-w-4xl flex-col gap-8 px-6 py-12">
      <header className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold">Bibliothèque de sources</h1>
        <p className="text-sm text-[var(--color-muted)]">
          Le corpus utilisé par le studio. Toute citation d&apos;une vidéo vient
          d&apos;ici — jamais d&apos;un texte rédigé par le modèle.
        </p>
      </header>

      <div className="flex flex-col gap-4">
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Rechercher : endurance, gratitude, 2:155…"
          aria-label="Rechercher dans le corpus"
          className="rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-sm"
        />

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setTheme(null)}
            aria-pressed={theme === null}
            className={`rounded-full border px-3.5 py-2.5 text-xs transition-colors ${
              theme === null
                ? "border-[var(--color-accent)] bg-[var(--color-accent-soft)] text-[var(--color-accent)]"
                : "border-[var(--color-border)] text-[var(--color-muted)]"
            }`}
          >
            Tous
          </button>
          {themes.map((name) => (
            <button
              key={name}
              type="button"
              onClick={() => setTheme(name === theme ? null : name)}
              aria-pressed={name === theme}
              className={`rounded-full border px-3.5 py-2.5 text-xs transition-colors ${
                name === theme
                  ? "border-[var(--color-accent)] bg-[var(--color-accent-soft)] text-[var(--color-accent)]"
                  : "border-[var(--color-border)] text-[var(--color-muted)] hover:border-[var(--color-accent)]"
              }`}
            >
              {themeLabel(name)}
            </button>
          ))}
        </div>

        <p className="text-xs text-[var(--color-muted)]" aria-live="polite">
          {loading ? "Recherche…" : <span className="tabular-nums">{total} résultat{total > 1 ? "s" : ""}</span>}
        </p>
      </div>

      {error ? (
        <p role="alert" className="text-sm text-[var(--color-state-failed)]">
          {error}
        </p>
      ) : null}

      <ul className="flex flex-col gap-4">
        {items.map((source) => (
          <li
            key={source.id}
            className="flex flex-col gap-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-5"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-medium">{source.label}</span>
              <span className="text-xs uppercase tracking-wide text-[var(--color-accent)]">
                {source.grade}
              </span>
            </div>

            {source.text_arabic ? (
              <p dir="rtl" lang="ar" className="arabic text-right">
                {source.text_arabic}
              </p>
            ) : null}

            <p className="text-sm leading-relaxed">{source.translations.fr}</p>

            <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--color-muted)]">
              {source.themes.map((name) => (
                <span
                  key={name}
                  className="rounded-full bg-[var(--color-accent-soft)] px-2 py-0.5 text-[var(--color-accent)]"
                >
                  {themeLabel(name)}
                </span>
              ))}
              {source.attribution ? <span>· {source.attribution}</span> : null}
            </div>
          </li>
        ))}
      </ul>

      {items.length > 0 && items.length < total ? (
        <div className="flex flex-col items-center gap-2">
          <button
            type="button"
            onClick={() => void loadMore()}
            disabled={loadingMore}
            className="rounded-md border border-[var(--color-border)] px-5 py-2.5 text-sm transition-colors hover:border-[var(--color-accent)] hover:text-[var(--color-accent)] disabled:opacity-50"
          >
            {loadingMore ? "Chargement…" : "Charger la suite"}
          </button>
          <p className="text-xs text-[var(--color-muted)]">
            <span className="tabular-nums">{items.length}</span> sur{" "}
            <span className="tabular-nums">{total}</span>
          </p>
        </div>
      ) : null}

      {!loading && items.length === 0 ? (
        <p className="rounded-md border border-dashed border-[var(--color-border)] px-6 py-10 text-center text-sm text-[var(--color-muted)]">
          Aucune source ne correspond. Essayez un autre mot, ou une référence
          comme <code>2:155</code>.
        </p>
      ) : null}
    </main>
  );
}

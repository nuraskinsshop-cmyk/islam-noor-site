"use client";

import { use, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import {
  ApiError,
  assets as assetsApi,
  job as jobApi,
  projects,
  publication as publicationApi,
  script as scriptApi,
  type Job,
  type MediaAsset,
  type Project,
  type Publication,
  type Readiness,
  type Script,
} from "@/lib/api";
import { JobProgress } from "@/components/job-progress";
import { StatusPill } from "@/components/status-pill";

const ROLE_LABELS: Record<string, string> = {
  accroche: "Accroche",
  contexte: "Contexte",
  citation: "Citation",
  explication: "Explication",
  conclusion: "Conclusion",
};

function formatSeconds(value: number): string {
  const minutes = Math.floor(value / 60);
  const seconds = Math.round(value % 60);
  return minutes > 0 ? `${minutes} min ${seconds}s` : `${seconds}s`;
}

export default function StudioPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const [project, setProject] = useState<Project | null>(null);
  const [draft, setDraft] = useState<Script | null>(null);
  const [run, setRun] = useState<Job | null>(null);
  const [files, setFiles] = useState<MediaAsset[]>([]);
  const [sent, setSent] = useState<Publication | null>(null);
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [starting, setStarting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const found = await projects.get(id);
      setProject(found);
      try {
        setDraft(await scriptApi.get(id));
      } catch (caught) {
        // 404 attendu tant que le script n'existe pas : ce n'est pas une erreur.
        if (!(caught instanceof ApiError && caught.status === 404)) throw caught;
        setDraft(null);
      }
      setFiles(await assetsApi.list(id));
      try {
        setRun(await jobApi.get(id));
      } catch (caught) {
        if (!(caught instanceof ApiError && caught.status === 404)) throw caught;
        setRun(null);
      }
      try {
        setSent(await publicationApi.get(id));
      } catch (caught) {
        if (!(caught instanceof ApiError && caught.status === 404)) throw caught;
        setSent(null);
      }
      try {
        setReadiness(await publicationApi.readiness(id));
      } catch {
        setReadiness(null);
      }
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
  }, [id, router]);

  useEffect(() => {
    void load();
  }, [load]);

  // Tant que la production tourne, on suit le flux plutot que d'interroger
  // le serveur en boucle ; a la fin, on relit le script une fois.
  useEffect(() => {
    if (!run || run.is_finished) return;
    return jobApi.watch(id, setRun, () => void load());
  }, [id, run, load]);

  async function handleValidate() {
    setError(null);
    try {
      setProject(await projects.validate(id));
      setReadiness(await publicationApi.readiness(id));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Validation impossible.");
    }
  }

  async function handlePublish() {
    setPublishing(true);
    setError(null);
    try {
      setSent(await publicationApi.send(id));
      setProject(await projects.get(id));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Publication impossible.");
    } finally {
      setPublishing(false);
    }
  }

  async function handleProduce(retry: boolean, autonome = false) {
    setStarting(true);
    setError(null);
    try {
      setRun(retry ? await jobApi.retry(id) : await jobApi.start(id, autonome));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Lancement impossible.");
    } finally {
      setStarting(false);
    }
  }

  async function handleGenerate() {
    setGenerating(true);
    setError(null);
    try {
      setDraft(await scriptApi.generate(id));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Génération impossible.");
    } finally {
      setGenerating(false);
    }
  }

  if (loading) {
    return <main className="mx-auto max-w-4xl px-6 py-12 text-sm text-[var(--color-muted)]">Chargement…</main>;
  }

  if (!project) {
    return (
      <main className="mx-auto max-w-4xl px-6 py-12">
        <p role="alert" className="text-sm text-[var(--color-state-failed)]">
          {error ?? "Projet introuvable."}
        </p>
        <Link href="/tableau-de-bord" className="text-sm underline">
          Retour au tableau de bord
        </Link>
      </main>
    );
  }

  return (
    <main className="mx-auto flex max-w-4xl flex-col gap-8 px-6 py-12">
      <nav className="text-sm">
        <Link href="/tableau-de-bord" className="-mx-2 -my-2 inline-block px-2 py-2.5 text-[var(--color-muted)] hover:underline">
          ← Tableau de bord
        </Link>
      </nav>

      <header className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-2xl font-semibold">{project.title}</h1>
          <StatusPill status={project.status} />
        </div>
        <p className="text-sm text-[var(--color-muted)]">{project.idea}</p>
        <p className="text-xs text-[var(--color-muted)]">
          <span className="tabular-nums">{project.target_duration_seconds}s</span> visées · format{" "}
          {project.video_format}
        </p>
      </header>

      {error ? (
        <p role="alert" className="text-sm text-[var(--color-state-failed)]">
          {error}
        </p>
      ) : null}

      {run ? (
        <JobProgress job={run} onRetry={() => void handleProduce(true)} />
      ) : (
        <section className="flex flex-col gap-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-5">
          <h2 className="text-lg font-medium">Production</h2>
          <p className="text-sm text-[var(--color-muted)]">
            Lancez la chaîne : écriture, rattachement des sources, contrôle de
            conformité. Chaque étape est reprise là où elle s&apos;arrête.
          </p>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={() => void handleProduce(false)}
              disabled={starting}
              className="rounded-md bg-[var(--color-accent)] px-4 py-2 text-sm font-medium text-[var(--color-accent-contrast)] disabled:opacity-50"
            >
              {starting ? "Lancement…" : "Lancer la production"}
            </button>
            <button
              type="button"
              onClick={() => void handleProduce(false, true)}
              disabled={starting}
              className="rounded-md border border-[var(--color-border)] px-4 py-2 text-sm transition-colors hover:bg-[var(--color-ground)] disabled:opacity-50"
            >
              Production autonome
            </button>
          </div>
          <p className="text-xs text-[var(--color-muted)]">
            En mode autonome la vidéo est publiée sans relecture, mais
            seulement si le script est conforme, sans avertissement, et si
            chaque citation s&apos;appuie sur une source de degré élevé.
          </p>
        </section>
      )}

      {files.length > 0 ? (
        <section className="flex flex-col gap-4">
          <h2 className="text-lg font-medium">Résultat</h2>
          {(() => {
            const piste = files.find((f) => f.kind === "audio");
            const vtt = files.find((f) => f.kind === "sous_titres");
            return (
              <div className="flex flex-col gap-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-5">
                {piste ? (
                  <>
                    <p className="text-xs text-[var(--color-muted)]">
                      Voix off ·{" "}
                      <span className="tabular-nums">
                        {piste.duration_seconds?.toFixed(1)} s
                      </span>{" "}
                      · moteur « {piste.producer} »
                    </p>
                    {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
                    <audio
                      controls
                      preload="none"
                      src={assetsApi.fileUrl(id, piste.id)}
                      className="w-full"
                    />
                  </>
                ) : null}
                <ul className="flex flex-wrap gap-3 text-xs">
                  {files
                    .filter((f) => f.kind === "sous_titres" || f.kind === "video")
                    .map((f) => (
                      <li key={f.id}>
                        <a
                          href={assetsApi.fileUrl(id, f.id)}
                          className="text-[var(--color-accent)] underline"
                        >
                          Télécharger {f.mime_type.includes("vtt") ? "les sous-titres (VTT)" : f.kind === "video" ? "la vidéo" : "les sous-titres (SRT)"}
                        </a>
                      </li>
                    ))}
                </ul>
                {vtt ? (
                  <p className="text-xs text-[var(--color-muted)]">
                    Les sous-titres sont calés sur la durée réelle de chaque
                    piste, mesurée après synthèse.
                  </p>
                ) : null}
              </div>
            );
          })()}
        </section>
      ) : null}

      {files.some((f) => f.kind === "video") ? (
        <section className="flex flex-col gap-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-5">
          <h2 className="text-lg font-medium">Publication</h2>
          {project.status === "a_valider" ? (
            <div className="flex flex-col gap-2 rounded-md border border-[var(--color-border)] bg-[var(--color-ground)] p-4">
              <p className="text-sm">
                Cette vidéo attend votre relecture. Regardez-la, puis validez-la
                pour pouvoir la publier.
              </p>
              <button
                type="button"
                onClick={() => void handleValidate()}
                className="self-start rounded-md border border-[var(--color-border)] px-4 py-2 text-sm transition-colors hover:bg-[var(--color-surface)]"
              >
                J&apos;ai relu, je valide
              </button>
            </div>
          ) : null}
          {sent && sent.status !== "en_attente" ? (
            <>
              <p className="text-sm">
                {sent.status === "envoyee" || sent.status === "publiee"
                  ? `Envoyée sur ${sent.platform}.`
                  : sent.status === "echec"
                    ? "Envoi refusé."
                    : "En attente d'envoi."}
                {sent.external_id ? (
                  <span className="text-[var(--color-muted)]">
                    {" "}
                    Identifiant {sent.external_id}.
                  </span>
                ) : null}
              </p>
              {sent.last_error ? (
                <p role="alert" className="text-xs text-[var(--color-state-failed)]">
                  {sent.last_error}
                </p>
              ) : null}
              <ol className="flex flex-col gap-1 text-xs text-[var(--color-muted)]">
                {sent.tries.map((t) => (
                  <li key={t.number}>
                    Tentative <span className="tabular-nums">{t.number}</span> ·{" "}
                    {t.succeeded ? "acceptée" : "échouée"}
                    {t.http_status ? ` (${t.http_status})` : ""} — {t.message}
                  </li>
                ))}
              </ol>
            </>
          ) : (
            <>
              {sent?.last_error ? (
                <p role="alert" className="text-sm text-[var(--color-state-failed)]">
                  {sent.last_error}
                </p>
              ) : null}
              {readiness ? (
                <p className="text-xs text-[var(--color-muted)]">
                  {readiness.autonomous_ready
                    ? "Cette vidéo remplit le seuil d'une publication sans relecture."
                    : `Relecture requise : ${readiness.reasons.join(" ")}`}
                </p>
              ) : null}
              <button
                type="button"
                onClick={() => void handlePublish()}
                disabled={publishing}
                className="self-start rounded-md bg-[var(--color-accent)] px-4 py-2 text-sm font-medium text-[var(--color-accent-contrast)] disabled:opacity-50"
              >
                {publishing
                  ? "Envoi…"
                  : sent && sent.attempts > 0
                    ? "Réessayer l'envoi"
                    : "Publier sur TikTok"}
              </button>
              <p className="text-xs text-[var(--color-muted)]">
                Rejouer cet envoi ne publiera jamais la vidéo deux fois. Le
                compte de publication se relie dans les{" "}
                <a href="/reglages" className="underline">réglages</a>.
              </p>
            </>
          )}
        </section>
      ) : null}

      <section className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-medium">Script</h2>
          <button
            type="button"
            onClick={handleGenerate}
            disabled={generating}
            className="rounded-md bg-[var(--color-accent)] px-4 py-2 text-sm font-medium text-[var(--color-accent-contrast)] disabled:opacity-50"
          >
            {generating ? "Génération…" : draft ? "Régénérer" : "Générer le script"}
          </button>
        </div>

        {draft ? (
          <>
            <div className="flex flex-wrap items-center gap-4 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-xs">
              <span
                className={
                  draft.is_compliant
                    ? "font-medium text-[var(--color-state-done)]"
                    : "font-medium text-[var(--color-state-failed)]"
                }
              >
                {draft.is_compliant ? "✓ Conforme" : "✕ Non conforme"}
              </span>
              <span className="tabular-nums text-[var(--color-muted)]">
                {formatSeconds(draft.estimated_duration)} estimées
              </span>
              <span className="text-[var(--color-muted)]">
                {draft.scenes.length} scènes · moteur « {draft.generator} »
              </span>
            </div>

            {!draft.is_compliant && draft.compliance_notes ? (
              <pre
                role="alert"
                className="whitespace-pre-wrap rounded-md border border-[var(--color-state-failed)] bg-[var(--color-surface)] p-4 text-xs text-[var(--color-state-failed)]"
              >
                {draft.compliance_notes}
              </pre>
            ) : null}

            <ol className="flex flex-col gap-3">
              {draft.scenes.map((scene) => (
                <li
                  key={scene.id}
                  className="flex flex-col gap-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-5"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
                    <span className="font-medium uppercase tracking-wide text-[var(--color-accent)]">
                      {scene.position}. {ROLE_LABELS[scene.role] ?? scene.role}
                    </span>
                    <span className="tabular-nums text-[var(--color-muted)]">
                      {scene.duration_seconds.toFixed(1)}s
                    </span>
                  </div>

                  {scene.on_screen_text ? (
                    <p dir="rtl" lang="ar" className="arabic text-right">
                      {scene.on_screen_text}
                    </p>
                  ) : null}

                  <p className="text-sm leading-relaxed">{scene.narration}</p>

                  {scene.sources.length > 0 ? (
                    <p className="text-xs text-[var(--color-accent)]">
                      Source vérifiée : {scene.sources.map((s) => s.label).join(", ")}
                    </p>
                  ) : null}

                  <p className="text-xs text-[var(--color-muted)]">{scene.visual_intent}</p>
                </li>
              ))}
            </ol>
          </>
        ) : (
          <p className="rounded-md border border-dashed border-[var(--color-border)] px-6 py-10 text-center text-sm text-[var(--color-muted)]">
            Pas encore de script. Chaque citation sera tirée du corpus vérifié,
            jamais rédigée par le modèle.
          </p>
        )}
      </section>
    </main>
  );
}

import Link from "next/link";

const PIPELINE = [
  { stage: "Script", detail: "Découpé en scènes, avec une intention visuelle par scène." },
  { stage: "Sources", detail: "Chaque citation vient du corpus vérifié, jamais du modèle." },
  { stage: "Voix off", detail: "Synthèse multi-voix, sous-titres alignés au mot." },
  { stage: "Rendu", detail: "1080×1920, prêt pour TikTok, Reels et Shorts." },
];

export default function Home() {
  return (
    <main className="mx-auto flex max-w-5xl flex-col gap-20 px-6 py-20">
      <header className="flex flex-col gap-6">
        <p className="text-sm uppercase tracking-widest text-[var(--color-muted)]">
          Noor Studio
        </p>
        <h1 className="max-w-2xl text-balance text-5xl font-semibold leading-tight">
          Une idée. Une vidéo. Des sources vérifiées.
        </h1>
        <p className="max-w-xl text-lg text-[var(--color-muted)]">
          Écrivez une phrase. Le studio écrit le script, retrouve le verset ou le
          hadith exact, enregistre la voix off, monte et rend la vidéo verticale.
        </p>
        <div className="flex gap-3">
          <Link
            href="/connexion"
            className="rounded-md bg-[var(--color-accent)] px-5 py-3 text-sm font-medium text-white transition-opacity hover:opacity-90"
          >
            Commencer
          </Link>
          <Link
            href="/tableau-de-bord"
            className="rounded-md border border-[var(--color-border)] px-5 py-3 text-sm font-medium transition-colors hover:bg-[var(--color-surface)]"
          >
            Mes vidéos
          </Link>
        </div>
      </header>

      <section className="grid gap-px overflow-hidden rounded-lg border border-[var(--color-border)] bg-[var(--color-border)] sm:grid-cols-2">
        {PIPELINE.map(({ stage, detail }) => (
          <article key={stage} className="flex flex-col gap-2 bg-[var(--color-surface)] p-6">
            <h2 className="font-semibold">{stage}</h2>
            <p className="text-sm text-[var(--color-muted)]">{detail}</p>
          </article>
        ))}
      </section>
    </main>
  );
}

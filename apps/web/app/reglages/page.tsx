"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { ApiError, accounts as accountsApi, type SocialAccount } from "@/lib/api";

const MESSAGES: Record<string, string> = {
  refus: "Vous avez refusé l'autorisation sur TikTok. Rien n'a été relié.",
  etat: "La demande n'a pas pu être vérifiée. Relancez le rattachement depuis cette page.",
  code: "TikTok n'a pas renvoyé de code d'autorisation.",
  echange: "L'échange avec TikTok a échoué. Réessayez dans un moment.",
};

function Reglages() {
  const params = useSearchParams();
  const [liste, setListe] = useState<SocialAccount[] | null>(null);
  const [configure, setConfigure] = useState(true);
  const [erreur, setErreur] = useState<string | null>(null);

  const charger = useCallback(async () => {
    try {
      const reponse = await accountsApi.list();
      setListe(reponse.accounts);
      setConfigure(reponse.tiktok_configured);
    } catch (caught) {
      setErreur(caught instanceof ApiError ? caught.message : "Chargement impossible.");
      setListe([]);
    }
  }, []);

  useEffect(() => {
    void charger();
  }, [charger]);

  const codeErreur = params.get("erreur");
  const relie = params.get("relie");

  async function delier(id: string) {
    setErreur(null);
    try {
      await accountsApi.unlink(id);
      await charger();
    } catch (caught) {
      setErreur(caught instanceof ApiError ? caught.message : "Suppression impossible.");
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-2xl flex-col gap-8 px-4 py-10 sm:px-6">
      <div className="flex flex-col gap-2">
        <Link
          href="/tableau-de-bord"
          className="-mx-2 -my-2 inline-block px-2 py-2.5 text-sm text-[var(--color-muted)] hover:underline"
        >
          ← Tableau de bord
        </Link>
        <h1 className="text-2xl font-semibold">Réglages</h1>
      </div>

      {codeErreur ? (
        <p role="alert" className="rounded-md border border-[var(--color-state-failed)] bg-[var(--color-surface)] p-4 text-sm text-[var(--color-state-failed)]">
          {MESSAGES[codeErreur] ?? "Le rattachement a échoué."}
        </p>
      ) : null}
      {relie ? (
        <p role="status" className="rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-sm">
          Compte TikTok relié.
        </p>
      ) : null}
      {erreur ? (
        <p role="alert" className="text-sm text-[var(--color-state-failed)]">{erreur}</p>
      ) : null}

      <section className="flex flex-col gap-4">
        <div className="flex flex-col gap-1">
          <h2 className="text-lg font-medium">Comptes de publication</h2>
          <p className="text-sm text-[var(--color-muted)]">
            Reliez le compte sur lequel les vidéos seront publiées. Noor Studio
            n&apos;accède qu&apos;à la publication et au nom du compte.
          </p>
        </div>

        {listVide(liste) ? (
          <div className="flex flex-col gap-3 rounded-lg border border-dashed border-[var(--color-border)] p-6">
            <p className="text-sm text-[var(--color-muted)]">Aucun compte relié.</p>
            {configure ? (
              <a
                href={accountsApi.linkUrl()}
                className="self-start rounded-md bg-[var(--color-accent)] px-4 py-2 text-sm font-medium text-[var(--color-accent-contrast)]"
              >
                Relier un compte TikTok
              </a>
            ) : (
              <p className="text-sm text-[var(--color-state-failed)]">
                Le rattachement TikTok n&apos;est pas configuré sur ce serveur.
                Renseignez la clé et le secret de l&apos;application TikTok.
              </p>
            )}
          </div>
        ) : (
          <ul className="flex flex-col gap-3">
            {(liste ?? []).map((compte) => (
              <li
                key={compte.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4"
              >
                <div className="flex flex-col gap-1">
                  <span className="font-medium">
                    {compte.handle ?? "Compte sans nom"}{" "}
                    <span className="text-sm font-normal text-[var(--color-muted)]">
                      · {compte.platform}
                    </span>
                  </span>
                  <span className="text-xs text-[var(--color-muted)]">
                    {compte.is_token_expired
                      ? "Accès expiré — reliez le compte à nouveau."
                      : "Accès valide."}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => void delier(compte.id)}
                  className="rounded-md border border-[var(--color-border)] px-3 py-1.5 text-sm transition-colors hover:bg-[var(--color-ground)]"
                >
                  Délier
                </button>
              </li>
            ))}
          </ul>
        )}

        <p className="text-xs text-[var(--color-muted)]">
          Tant que l&apos;application TikTok n&apos;a pas passé l&apos;audit de
          l&apos;API de publication, les vidéos envoyées restent en visibilité
          privée sur votre compte.
        </p>
      </section>
    </main>
  );
}

function listVide(liste: SocialAccount[] | null): boolean {
  return liste !== null && liste.length === 0;
}

export default function Page() {
  return (
    <Suspense fallback={<main className="p-10 text-sm text-[var(--color-muted)]">Chargement…</main>}>
      <Reglages />
    </Suspense>
  );
}

"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";

import { auth, type AuthProvider } from "@/lib/api";

const PROVIDER_LABELS: Record<AuthProvider, string> = {
  google: "Continuer avec Google",
  github: "Continuer avec GitHub",
};

const ERROR_MESSAGES: Record<string, string> = {
  acces_refuse: "Vous avez refusé l'accès. Réessayez pour vous connecter.",
  etat_invalide: "Le lien de connexion a expiré. Relancez la connexion.",
  echec_fournisseur:
    "Le fournisseur n'a pas confirmé votre identité. Réessayez dans un instant.",
};

function LoginPanel() {
  const errorCode = useSearchParams().get("erreur");
  const [available, setAvailable] = useState<AuthProvider[] | null>(null);
  const [unreachable, setUnreachable] = useState(false);

  useEffect(() => {
    auth
      .providers()
      .then(({ available: list }) => setAvailable(list))
      .catch(() => setUnreachable(true));
  }, []);

  return (
    <div className="flex w-full max-w-sm flex-col gap-8">
      <header className="flex flex-col gap-2">
        <h1 className="text-3xl font-semibold">Connexion</h1>
        <p className="text-sm text-[var(--color-muted)]">
          Aucun mot de passe : votre compte est rattaché à Google ou GitHub.
        </p>
      </header>

      {errorCode ? (
        <p
          role="alert"
          className="rounded-md border border-[var(--color-state-failed)] px-4 py-3 text-sm text-[var(--color-state-failed)]"
        >
          {ERROR_MESSAGES[errorCode] ?? "La connexion a échoué. Réessayez."}
        </p>
      ) : null}

      <div className="flex flex-col gap-3">
        {available === null && !unreachable ? (
          <p className="text-sm text-[var(--color-muted)]">Chargement…</p>
        ) : null}

        {unreachable ? (
          <p role="alert" className="text-sm text-[var(--color-state-failed)]">
            Le serveur est injoignable. Démarrez l&apos;API, puis rechargez la page.
          </p>
        ) : null}

        {available?.map((provider) => (
          <a
            key={provider}
            href={auth.loginUrl(provider)}
            className="rounded-md bg-[var(--color-accent)] px-4 py-3 text-center text-sm font-medium text-white transition-opacity hover:opacity-90"
          >
            {PROVIDER_LABELS[provider]}
          </a>
        ))}

        {available?.length === 0 ? (
          <p className="rounded-md border border-[var(--color-border)] px-4 py-3 text-sm text-[var(--color-muted)]">
            Aucun fournisseur n&apos;est configuré sur ce serveur. Renseignez les
            identifiants Google ou GitHub dans <code>services/api/.env</code>.
          </p>
        ) : null}
      </div>
    </div>
  );
}

export default function ConnexionPage() {
  return (
    <main className="flex min-h-dvh items-center justify-center px-6 py-16">
      <Suspense fallback={<p className="text-sm text-[var(--color-muted)]">Chargement…</p>}>
        <LoginPanel />
      </Suspense>
    </main>
  );
}

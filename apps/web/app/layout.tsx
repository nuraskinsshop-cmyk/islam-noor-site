import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Amiri } from "next/font/google";

import "./globals.css";

/**
 * La police arabe est embarquee, pas empruntee au systeme : sans elle, les
 * lettres se lient mal et le texte coranique devient illisible chez la
 * plupart des visiteurs. `next/font` la telecharge a la compilation et la
 * sert depuis notre domaine — aucune requete vers un tiers a l'execution.
 */
const amiri = Amiri({
  subsets: ["arabic"],
  weight: ["400", "700"],
  variable: "--font-arabic-loaded",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Noor Studio",
  description:
    "Transformez une idée en vidéo verticale sous-titrée, avec des sources vérifiées.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="fr" className={amiri.variable}>
      <body>{children}</body>
    </html>
  );
}

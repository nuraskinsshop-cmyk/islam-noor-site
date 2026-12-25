# 2. Architecture technique

## 2.1 Vue d'ensemble

```mermaid
graph TD
    U[Navigateur] -->|HTTPS| W[Next.js / Vercel]
    W -->|REST + SSE| A[FastAPI]
    A --> P[(PostgreSQL)]
    A --> R[(Redis)]
    A --> S[Stockage S3 / Supabase]
    R --> K[Workers de rendu]
    K --> S
    K --> P
    K --> L[LLM]
    K --> T[TTS]
    K --> M[Banques média]
    A --> X[TikTok / Instagram]
```

Trois processus séparés, trois cycles de vie différents :

- **`apps/web`** — Next.js (App Router). Rendu serveur, aucun secret côté client.
- **`services/api`** — FastAPI. Sans état, répond en millisecondes, ne rend jamais
  de vidéo lui-même.
- **`services/api/worker`** — consommateurs de la file. Longs, gourmands,
  scalables horizontalement, redémarrables sans perte.

La séparation API / worker est la décision structurante du projet. Elle vient
directement de la contrainte §1.5 : un rendu dure des minutes, une requête HTTP
dure des secondes.

## 2.2 Choix technologiques

| Couche | Choix | Motif |
|---|---|---|
| Frontend | Next.js 15, React 19, TypeScript strict, Tailwind CSS 4 | Rendu serveur pour la vitrine, client réactif pour le studio |
| Backend | Python 3.12, FastAPI, Pydantic v2 | L'écosystème vidéo/IA est en Python ; typage de bout en bout |
| Base | PostgreSQL 16 + SQLAlchemy 2 + Alembic | Relationnel, transactions, `jsonb` pour les timelines |
| File | Redis + ARQ | Asynchrone natif, léger, suffisant à cette échelle |
| Stockage | S3 compatible (Supabase Storage) | URLs signées, pas de fichier servi par l'API |
| Auth | OAuth 2.0 Google + GitHub, session par cookie httpOnly | Aucun mot de passe stocké |
| Vidéo | FFmpeg piloté en Python | Contrôle total du rendu, pas de dépendance propriétaire |
| Observabilité | Logs JSON structurés, Sentry, `/health` | Traçabilité par `job_id` |

**Pourquoi ARQ plutôt que Celery.** Celery reste synchrone dans son cœur et
impose une configuration lourde. ARQ est écrit pour asyncio, partage le même
Redis que le cache, et le pipeline passe l'essentiel de son temps à attendre des
appels réseau (LLM, TTS, téléchargements) — donc en E/S, pas en CPU.

**Pourquoi FFmpeg direct plutôt que MoviePy.** MoviePy charge les frames en
mémoire ; sur du 1080×1920 à 30 fps, l'empreinte devient ingérable. Un graphe de
filtres FFmpeg construit programmatiquement fait le même travail en streaming.

## 2.3 Le pipeline de production

C'est le cœur du produit. Dix étapes, chacune isolée, reprenable, et tracée.

```mermaid
graph LR
    S1[1. Idee] --> S2[2. Script]
    S2 --> S3[3. Sources]
    S3 --> S4[4. Controle]
    S4 --> S5[5. Voix off]
    S5 --> S6[6. Alignement]
    S6 --> S7[7. Visuels]
    S7 --> S8[8. Montage]
    S8 --> S9[9. Rendu]
    S9 --> S10[10. Publication]
```

| # | Étape | Entrée | Sortie | Reprise |
|---|---|---|---|---|
| 1 | Idée | Texte libre + format | `Project` | — |
| 2 | Script | Idée, ton, durée cible | Scènes structurées | Oui |
| 3 | Sources | Thème détecté | Références du corpus | Oui |
| 4 | Contrôle | Script + sources | Verdict + annotations | Oui |
| 5 | Voix off | Script validé | Piste audio | Oui |
| 6 | Alignement | Audio + texte | Sous-titres au mot | Oui |
| 7 | Visuels | Scènes | Plans média sélectionnés | Oui |
| 8 | Montage | Tout ce qui précède | Timeline JSON | Oui |
| 9 | Rendu | Timeline | MP4 + vignette | Oui |
| 10 | Publication | MP4 + légende | ID de post | Oui |

### L'étape 3 est la garantie du produit

Le LLM ne **rédige jamais** une citation. Il produit un besoin :
`{ "type": "verset", "theme": "patience_dans_l_epreuve" }`.
Le service de sources interroge le corpus en base et renvoie le texte exact,
la traduction et la référence. Le texte inséré dans la vidéo vient de la base,
pas du modèle. C'est la réponse directe au risque §1.6.

L'étape 4 rejette ensuite tout script contenant du texte entre guillemets qui
n'est pas rattaché à un `source_id` — un script non conforme n'atteint jamais le
rendu.

## 2.4 Modèle de données

```mermaid
erDiagram
    users ||--o{ projects : possede
    users ||--o{ social_accounts : connecte
    projects ||--|| scripts : contient
    scripts ||--o{ scenes : compose
    scenes }o--o{ sources : cite
    projects ||--o{ render_jobs : declenche
    render_jobs ||--o| videos : produit
    videos ||--o{ publications : diffuse
```

Tables principales :

- `users` — identité, quotas, rôle
- `social_accounts` — jetons OAuth chiffrés, par plateforme
- `projects` — idée, format, statut, préférences
- `scripts` / `scenes` — texte, durée, intention visuelle
- `sources` — corpus : versets et hadiths, référence, degré, traductions
- `scene_sources` — rattachement vérifié entre une scène et une source
- `media_assets` — banque locale, licence, empreinte
- `render_jobs` — état, étape courante, progression, erreur, coût
- `videos` — chemin de stockage, durée, résolution, vignette
- `publications` — plateforme, ID distant, statut, horodatage

Deux principes : les jetons OAuth sont chiffrés au repos (jamais en clair même en
base) ; la timeline de montage est stockée en `jsonb` pour rejouer un rendu à
l'identique après un changement de code.

## 2.5 Sécurité

- Jetons de session en cookie `httpOnly` + `SameSite=Lax`, jamais en `localStorage`.
- Jetons de plateforme chiffrés (Fernet, clé hors dépôt), déchiffrés uniquement
  au moment de l'appel API.
- Toute requête sur une ressource vérifie la propriété (`user_id`) — pas
  seulement l'authentification.
- URLs de médias signées et expirantes ; aucun bucket public.
- Limitation de débit par utilisateur sur les routes coûteuses (génération, rendu).
- Validation Pydantic stricte en entrée, schémas de réponse explicites en sortie.
- Aucun secret dans le dépôt : `.env.example` documente, `.env` est ignoré.

## 2.6 Organisation du dépôt

```
islam-noor-site/
├── index.html, privacy.html, terms.html   # vitrine légale existante, inchangée
├── docs/                                   # analyse, architecture, maquettes, plan
├── apps/web/                               # Next.js
│   ├── app/                                # routes App Router
│   ├── components/                         # composants UI
│   └── lib/                                # client API, types partagés
├── services/api/                           # FastAPI
│   ├── app/api/                            # routes HTTP
│   ├── app/core/                           # config, sécurité, base
│   ├── app/models/                         # SQLAlchemy
│   ├── app/schemas/                        # Pydantic
│   ├── app/services/                       # LLM, sources, TTS, média
│   ├── app/pipeline/                       # les 10 étapes
│   └── app/worker/                         # ARQ
└── infra/                                  # docker-compose, migrations, CI
```

Règle de dépendance : `api/` → `services/` → `models/`. Jamais l'inverse. Le
pipeline ne connaît pas HTTP ; les routes ne connaissent pas FFmpeg.

# 4. Plan de développement par étapes

Chaque étape se termine par quelque chose d'exécutable et de démontrable. Aucune
étape ne dépend d'une étape ultérieure.

## Étape 0 — Fondations *(fait)*

- Documentation d'analyse, d'architecture et de maquettes
- Squelette du dépôt : `apps/web`, `services/api`, `infra`
- `docker-compose` : PostgreSQL, Redis, API, worker
- Configuration typée, `.env.example`, `/health`

**Livrable** : `docker compose up` démarre la pile ; l'API répond.

## Étape 1 — Socle de données et authentification *(fait)*

- Modèles SQLAlchemy et migrations Alembic
- OAuth Google et GitHub, session par cookie httpOnly
- CRUD projets, cloisonnement par utilisateur
- Frontend : accueil, connexion, tableau de bord vide

**Livrable** : se connecter, créer un projet, le retrouver après reconnexion.

Vérifié contre PostgreSQL 16 : 14 tests automatisés, dont le cloisonnement
par propriétaire, et un parcours navigateur complet sur les trois écrans.

## Étape 2 — Corpus de sources *(fait)*

- Chargement du corpus (versets, hadiths, références, degrés, traductions)
- Recherche plein texte et par thème
- API `/sources`
- Frontend : bibliothèque de sources

**Livrable** : rechercher une source vérifiée depuis l'interface.

## Étape 3 — Génération de script

- Service LLM avec sortie structurée (scènes typées)
- Rattachement des sources par `source_id`, jamais par texte libre
- Contrôle de conformité : rejet de toute citation non rattachée
- Frontend : éditeur de script et de scènes

**Livrable** : une idée produit un script en scènes, chaque citation vérifiée.

## Étape 4 — File de tâches et progression *(fait)*

- Worker ARQ, création de `render_jobs`
- Étapes reprenables, journalisation par `job_id`
- SSE `GET /jobs/{id}/events`
- Frontend : colonne pipeline animée par les événements réels

**Livrable** : lancer un travail et suivre ses étapes en direct.

## Étape 5 — Voix off et sous-titres *(fait)*

- TTS multi-voix (FR/AR/EN), stockage de la piste
- Alignement au mot pour les sous-titres
- Frontend : choix de voix, prévisualisation audio

**Livrable** : le script devient une piste audio sous-titrée.

## Étape 6 — Visuels et montage *(fait)*

- Sélection de médias sous licence, liste de rejet appliquée
- Construction de la timeline `jsonb`
- Frontend : bande de scènes, remplacement d'un visuel

**Livrable** : une timeline complète, prévisualisable.

## Étape 7 — Rendu vidéo *(fait)*

- Graphe de filtres FFmpeg : 1080×1920, incrustation des sous-titres, mixage
- Vignette, upload vers le stockage, URL signée
- Frontend : lecteur d'aperçu, téléchargement MP4

**Livrable** : le produit complet en mode export. C'est la v1 utilisable.

## Étape 8 — Publication TikTok *(fait)*

- OAuth TikTok, jetons chiffrés, rafraîchissement
- Envoi idempotent, journal des tentatives, reprise sur échec
- Frontend : écran de publication

**Livrable** : publier depuis l'application.

## Étape 9 — Mode autonome *(fait)*

- Enchaînement complet sans intervention, seuil de validation configurable
- Planification récurrente
- Quotas et suivi des coûts par compte

**Livrable** : une idée en entrée, une vidéo publiée en sortie.

## Étape 10 — Durcissement *(fait)*

- Tests : unitaires sur le pipeline, intégration sur l'API, bout en bout sur le studio
- Limitation de débit, Sentry, métriques
- CI : lint, types, tests, build des images

**Livrable** : pile prête pour la production.

## Ordre des dépendances

```mermaid
graph LR
    E0[0 Fondations] --> E1[1 Auth]
    E1 --> E2[2 Sources]
    E1 --> E4[4 File]
    E2 --> E3[3 Script]
    E3 --> E5[5 Voix]
    E4 --> E5
    E5 --> E6[6 Montage]
    E6 --> E7[7 Rendu]
    E7 --> E8[8 Publication]
    E8 --> E9[9 Autonome]
    E9 --> E10[10 Durcissement]
```

Les étapes 2 et 4 sont parallélisables une fois l'étape 1 terminée.

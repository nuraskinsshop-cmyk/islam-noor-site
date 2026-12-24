# Noor Studio — documentation

Analyse, architecture et plan de développement de la plateforme de production
vidéo automatisée adossée au site `islam-noor-site`.

| Document | Contenu |
|---|---|
| [01 — Analyse](./01-analyse.md) | Point de départ, utilisateurs, contraintes, risques, périmètre v1 |
| [02 — Architecture](./02-architecture.md) | Composants, choix techniques, pipeline en 10 étapes, modèle de données, sécurité |
| [03 — Maquettes](./03-maquettes.md) | Écrans, système visuel, priorisation des fonctionnalités |
| [04 — Plan](./04-plan-developpement.md) | Développement en 11 étapes livrables |

## Démarrage local

```bash
cp services/api/.env.example services/api/.env   # puis renseigner les secrets
docker compose -f infra/docker-compose.yml up --build
```

API sur `http://localhost:8000` (`/docs` en local), santé sur
`http://localhost:8000/api/v1/health`.

```bash
cd apps/web && npm install && npm run dev
```

Frontend sur `http://localhost:3000`.

## Note sur le site statique

Les fichiers `index.html`, `privacy.html`, `terms.html` et le fichier de
vérification TikTok à la racine restent inchangés : ils servent la validation
développeur TikTok et ne font pas partie de l'application.

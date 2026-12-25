# Noor Studio — documentation

Analyse, architecture et plan de développement de la plateforme de production
vidéo automatisée adossée au site `islam-noor-site`.

| Document | Contenu |
|---|---|
| [01 — Analyse](./01-analyse.md) | Point de départ, utilisateurs, contraintes, risques, périmètre v1 |
| [02 — Architecture](./02-architecture.md) | Composants, choix techniques, pipeline en 10 étapes, modèle de données, sécurité |
| [03 — Maquettes](./03-maquettes.md) | Écrans, système visuel, priorisation des fonctionnalités |
| [04 — Plan](./04-plan-developpement.md) | Développement en 11 étapes livrables |
| [05 — Exploitation](./05-exploitation.md) | Installer, configurer, lancer, vérifier, déployer |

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

## Migrations

```bash
cd services/api
alembic upgrade head                    # appliquer
alembic revision --autogenerate -m "…"  # créer, après modification des modèles
```

## Tests

Les tests tournent contre un vrai PostgreSQL : le schéma utilise des types et
des contraintes propres à Postgres, un SQLite en mémoire ne prouverait rien.

```bash
docker compose -f infra/docker-compose.yml up -d db
cd services/api && pytest           # 14 tests
ruff check app tests && mypy app
cd ../../apps/web && npm run typecheck && npm run build
```

## Connexion

Créez une application OAuth chez Google et chez GitHub, puis renseignez leurs
identifiants dans `services/api/.env`. L'URL de retour à déclarer est :

```
http://localhost:8000/api/v1/auth/google/callback
http://localhost:8000/api/v1/auth/github/callback
```

Tant qu'aucun fournisseur n'est configuré, l'écran de connexion le dit
explicitement plutôt que d'afficher un bouton qui échouerait.

## Note sur le site statique

Les fichiers `index.html`, `privacy.html`, `terms.html` et le fichier de
vérification TikTok à la racine restent inchangés : ils servent la validation
développeur TikTok et ne font pas partie de l'application.

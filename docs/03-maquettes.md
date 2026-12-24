# 3. Maquettes de l'interface

## 3.1 Principe directeur

L'interface a un seul travail : **rendre l'attente lisible**. Une vidéo met une à
trois minutes à se produire ; pendant ce temps l'utilisateur doit voir ce qui se
passe, pouvoir corriger, et ne jamais douter que le système travaille.

Trois conséquences de conception :

1. Le pipeline est **visible**, pas caché derrière un spinner. Les dix étapes du
   §2.3 sont l'ossature de l'écran principal.
2. Chaque étape terminée est **modifiable** sans tout relancer. Corriger un mot
   du script ne doit pas réenregistrer la voix off de toute la vidéo.
3. Les **sources sont au premier plan**, jamais dans un panneau secondaire. C'est
   la promesse du produit ; elle doit être visible à l'écran.

## 3.2 Écrans

### A — Accueil (public)

Objectif unique : comprendre le produit en dix secondes et essayer.

```
┌──────────────────────────────────────────────┐
│  Noor Studio              Connexion  Essayer │
├──────────────────────────────────────────────┤
│                                              │
│   Une idée. Une vidéo. Sources vérifiées.    │
│                                              │
│   ┌────────────────────────────┐  ┌───────┐  │
│   │ Écrivez votre idée…        │  │ 9:16  │  │
│   └────────────────────────────┘  │ démo  │  │
│           [ Générer ]             │ vidéo │  │
│                                   └───────┘  │
├──────────────────────────────────────────────┤
│  Comment ça marche — 3 blocs                 │
│  Script vérifié · Voix + sous-titres · Publi.│
└──────────────────────────────────────────────┘
```

### B — Tableau de bord

Liste des projets, statut par pastille, action rapide « Nouvelle vidéo ».
Colonnes : miniature, titre, format, état, durée, date. Filtres par état.

### C — Studio (écran principal)

Trois colonnes. C'est ici que se passe 90 % de l'usage.

```
┌─────────────┬──────────────────────┬───────────────┐
│ PIPELINE    │   APERÇU 9:16        │  INSPECTEUR   │
│             │                      │               │
│ ✓ Idée      │   ┌────────────┐     │  Scène 2      │
│ ✓ Script    │   │            │     │  ───────────  │
│ ✓ Sources   │   │   vidéo    │     │  Texte        │
│ ✓ Contrôle  │   │  verticale │     │  [        ]   │
│ ● Voix off  │   │            │     │               │
│ ○ Visuels   │   │  sous-     │     │  Source       │
│ ○ Montage   │   │  titres    │     │  Coran 2:155  │
│ ○ Rendu     │   └────────────┘     │  ✓ vérifiée   │
│             │   ▶ ──●────── 0:12   │               │
│ ~40 s       │                      │  Visuel       │
│             │   [scène][scène][+]  │  [miniature]  │
└─────────────┴──────────────────────┴───────────────┘
```

- **Colonne gauche** : les étapes, leur état, l'estimation d'attente. Une étape
  terminée est cliquable et ramène à son inspecteur.
- **Colonne centrale** : lecteur au format de sortie réel, jamais recadré, plus
  la bande de scènes.
- **Colonne droite** : l'inspecteur de la sélection courante. La source occupe un
  bloc dédié avec son statut de vérification.

État de progression poussé par **SSE** depuis `GET /jobs/{id}/events` — pas de
sondage.

### D — Publication

Choix des comptes connectés, légende générée et éditable, hashtags, date de
publication, aperçu par plateforme. Un bouton par destination, avec le statut de
la dernière tentative et un bouton « Réessayer » si elle a échoué.

### E — Bibliothèque de sources

Recherche dans le corpus, filtre par recueil et par degré d'authenticité,
insertion directe dans une scène. Cet écran rend le corpus tangible : c'est la
preuve visible que les citations ne sont pas inventées.

## 3.3 Système visuel

- **Format de référence** : tout aperçu est en 9:16. L'interface s'adapte à la
  vidéo, jamais l'inverse.
- **Couleur d'état** : une seule échelle sémantique (attente / en cours / validé /
  erreur), distincte de la couleur d'accent de la marque.
- **Typographie** : une graisse forte pour les titres de scène, des chiffres
  tabulaires partout où des durées s'alignent (`font-variant-numeric`).
- **Arabe** : direction RTL, taille augmentée, police dédiée pour le texte
  coranique. Le mélange FR/AR dans un même bloc impose `dir="auto"` par segment.
- **Thèmes clair et sombre** traités à parité, pilotés par jetons CSS.
- **Accessibilité** : focus clavier visible, `prefers-reduced-motion` respecté,
  contrôles du lecteur atteignables au clavier.

## 3.4 Priorisation des fonctionnalités

| Priorité | Fonctionnalité | Justification |
|---|---|---|
| P0 | Idée → script → sources → rendu → export MP4 | Sans cela il n'y a pas de produit |
| P0 | Authentification OAuth + projets par utilisateur | Prérequis de toute persistance |
| P0 | Corpus de sources vérifiées + contrôle | La garantie qui différencie le produit |
| P0 | Progression temps réel du rendu | Sans elle l'attente est vécue comme une panne |
| P1 | Publication TikTok | Objectif déclaré, mais l'export couvre le besoin en secours |
| P1 | Édition de scène et re-rendu partiel | Rend le résultat corrigeable |
| P1 | Bibliothèque de sources | Confiance et réutilisation |
| P2 | Instagram, YouTube Shorts | Réplication d'un connecteur déjà éprouvé |
| P2 | Planification, files de publication | Utile au-delà d'un compte unique |
| P3 | Modèles visuels, marque personnalisée, analytics | Confort |

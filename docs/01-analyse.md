# 1. Analyse du projet — Noor Studio

## 1.1 Point de départ

Le dépôt `islam-noor-site` contient aujourd'hui quatre fichiers statiques :

| Fichier | Rôle |
|---|---|
| `index.html` | Page vitrine minimale |
| `privacy.html` | Politique de confidentialité (exigée par TikTok Developers) |
| `terms.html` | Conditions d'utilisation (exigées par TikTok Developers) |
| `tiktok<code>.html` | Fichier de vérification de propriété du domaine TikTok |

Ces pages existent pour valider une application développeur TikTok. La politique
de confidentialité annonce déjà l'intention réelle du projet : *« Videos are
published automatically on TikTok and Instagram for educational purposes »*.

Le site n'est donc pas le produit : c'est la **façade légale** du produit. Le
produit est la plateforme décrite ci-dessous.

## 1.2 Le produit visé

**Noor Studio** est une plateforme qui transforme une idée écrite en une phrase
en une vidéo verticale complète, prête à publier sur TikTok, Instagram Reels et
YouTube Shorts — sans montage manuel.

L'utilisateur écrit : *« Explique la patience dans l'épreuve »*.
La plateforme rend : une vidéo 1080×1920, sous-titrée, avec voix off, musique
d'ambiance, visuels, et sources citées à l'écran.

## 1.3 Utilisateurs et besoins

| Persona | Besoin | Contrainte |
|---|---|---|
| Créateur de contenu solo | Publier 1 à 3 vidéos par jour sans passer 4 h au montage | Aucune compétence technique |
| Association / mosquée | Diffuser des rappels vérifiés, cohérents avec sa ligne éditoriale | Validation humaine obligatoire avant publication |
| Éditeur multi-comptes | Gérer plusieurs chaînes et planifier les publications | Traçabilité, rôles, quotas |

## 1.4 Contraintes propres à ce domaine

Ce n'est pas un générateur de vidéos générique. Le domaine impose des règles que
l'architecture doit refléter, pas contourner :

1. **Exactitude doctrinale.** Un modèle de langage hallucine. Un verset ou un
   hadith inventé est une faute grave, pas un bug cosmétique. Toute citation doit
   provenir d'un corpus vérifié en base, jamais du texte libre généré par le LLM.
2. **Traçabilité des sources.** Chaque citation affichée porte sa référence
   (sourate:verset, recueil/numéro, degré d'authenticité). La référence est une
   donnée, pas une chaîne dans le script.
3. **Validation humaine.** Le mode « autonome » du cahier des charges s'entend
   *techniquement* autonome : aucun montage manuel. Une revue humaine avant
   publication reste un état du workflow, activable par compte.
4. **Représentation visuelle.** Pas de représentation figurée des prophètes ni
   de personnages. Le sélecteur de visuels doit appliquer une liste de rejet.
5. **Droits.** Musique et images doivent provenir de banques sous licence
   explicite, stockées avec leur licence en base.

## 1.5 Contraintes techniques

- **Le rendu vidéo est long** (30 s à 3 min de calcul par vidéo). Il ne peut pas
  vivre dans un cycle requête/réponse HTTP → file de tâches obligatoire.
- **Le rendu est coûteux en CPU/RAM.** Les workers doivent être dimensionnés et
  isolés du serveur d'API.
- **Les APIs de publication sont fragiles** : quotas TikTok, expiration des
  jetons, échecs partiels. Chaque publication doit être idempotente et rejouable.
- **Les coûts d'inférence** (LLM + TTS) sont facturés à l'usage → compteur de
  quota par utilisateur, obligatoire dès la v1.

## 1.6 Risques identifiés

| Risque | Impact | Réponse retenue |
|---|---|---|
| Hallucination de citation | Critique | Corpus en base : le LLM choisit une référence, il ne la rédige pas |
| Révocation de l'accès TikTok | Élevé | Publication découplée du rendu ; export manuel toujours disponible |
| Explosion des coûts d'inférence | Élevé | Quotas par compte, cache de scripts, modèles adaptés à chaque étape |
| File de rendu saturée | Moyen | Priorités par file, autoscaling des workers, estimation d'attente affichée |
| Contenu signalé par la plateforme | Moyen | Journal de publication + statut de modération remonté dans l'app |

## 1.7 Périmètre de la v1

**Inclus.** Idée → script → citations vérifiées → voix off → visuels → montage →
sous-titres → rendu 9:16 → prévisualisation → export MP4 → publication TikTok.

**Exclu de la v1.** Édition image par image, multi-langue au-delà de FR/AR/EN,
avatars animés, collaboration temps réel, application mobile native.

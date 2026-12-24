from enum import StrEnum


class UserRole(StrEnum):
    """Niveau d'acces d'un compte."""

    MEMBRE = "membre"
    EDITEUR = "editeur"
    ADMIN = "admin"


class AuthProvider(StrEnum):
    """Fournisseur d'identite utilise pour se connecter."""

    GOOGLE = "google"
    GITHUB = "github"


class SocialPlatform(StrEnum):
    """Plateforme de publication des videos."""

    TIKTOK = "tiktok"
    INSTAGRAM = "instagram"
    YOUTUBE = "youtube"


class VideoFormat(StrEnum):
    """Format de sortie. Le vertical est le defaut du produit."""

    VERTICAL_9_16 = "9:16"
    CARRE_1_1 = "1:1"
    HORIZONTAL_16_9 = "16:9"


class ProjectStatus(StrEnum):
    """Etat d'un projet dans le pipeline de production."""

    BROUILLON = "brouillon"
    EN_PRODUCTION = "en_production"
    A_VALIDER = "a_valider"
    PRET = "pret"
    PUBLIE = "publie"
    ECHEC = "echec"

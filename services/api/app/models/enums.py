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

    @property
    def dimensions(self) -> tuple[int, int]:
        return {
            VideoFormat.VERTICAL_9_16: (1080, 1920),
            VideoFormat.CARRE_1_1: (1080, 1080),
            VideoFormat.HORIZONTAL_16_9: (1920, 1080),
        }[self]


class ProjectStatus(StrEnum):
    """Etat d'un projet dans le pipeline de production."""

    BROUILLON = "brouillon"
    EN_PRODUCTION = "en_production"
    A_VALIDER = "a_valider"
    PRET = "pret"
    PUBLIE = "publie"
    ECHEC = "echec"


class SourceKind(StrEnum):
    """Nature d'une citation du corpus."""

    VERSET = "verset"
    HADITH = "hadith"


class SourceGrade(StrEnum):
    """Degre d'authenticite. Le Coran est mutawatir par nature."""

    MUTAWATIR = "mutawatir"
    SAHIH = "sahih"
    HASAN = "hasan"
    DAIF = "daif"


class SceneRole(StrEnum):
    """Role d'une scene dans la narration."""

    ACCROCHE = "accroche"
    CONTEXTE = "contexte"
    CITATION = "citation"
    EXPLICATION = "explication"
    CONCLUSION = "conclusion"


class JobStage(StrEnum):
    """Les dix etapes du pipeline, dans l'ordre d'execution."""

    IDEE = "idee"
    SCRIPT = "script"
    SOURCES = "sources"
    CONTROLE = "controle"
    VOIX = "voix"
    ALIGNEMENT = "alignement"
    VISUELS = "visuels"
    MONTAGE = "montage"
    RENDU = "rendu"
    PUBLICATION = "publication"

    @classmethod
    def ordered(cls) -> list["JobStage"]:
        return list(cls)

    @property
    def position(self) -> int:
        return self.ordered().index(self) + 1


class JobStatus(StrEnum):
    """Etat d'un travail de production."""

    EN_ATTENTE = "en_attente"
    EN_COURS = "en_cours"
    TERMINE = "termine"
    ECHEC = "echec"
    ANNULE = "annule"


class MediaKind(StrEnum):
    """Nature d'un fichier produit ou utilise par un projet."""

    FOND = "fond"
    AUDIO = "audio"
    TEXTURE = "texture"
    VOIX = "voix"
    SOUS_TITRES = "sous_titres"
    VIDEO = "video"
    MINIATURE = "miniature"


class PublicationStatus(StrEnum):
    """Suivi d'une tentative de publication."""

    EN_ATTENTE = "en_attente"
    ENVOYEE = "envoyee"
    PUBLIEE = "publiee"
    ECHEC = "echec"

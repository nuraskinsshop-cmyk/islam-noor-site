"""Sous-titres cales sur la voix.

Le calage est exact au niveau de la scene : chaque piste est mesuree avec
ffprobe, donc une scene commence et finit a la milliseconde pres. A
l'interieur d'une scene, le texte est decoupe en fragments et reparti au
prorata du nombre de caracteres — c'est une approximation, assumee, et
largement suffisante pour des fragments de deux a trois secondes. Un calage
mot a mot demanderait une transcription forcee ; ce n'est pas necessaire ici.
"""

from dataclasses import dataclass

# Longueur d'un fragment : deux lignes lisibles sur un ecran vertical.
MAX_CHARS = 42
MIN_FRAGMENT_SECONDS = 0.7


@dataclass(slots=True)
class Cue:
    """Un fragment de sous-titre, avec ses bornes en secondes."""

    index: int
    start: float
    end: float
    text: str

    @property
    def duration(self) -> float:
        return round(self.end - self.start, 3)


def split_text(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    """Decoupe sur les mots, en fragments de longueur comparable.

    Un remplissage glouton produit une derniere ligne orpheline (« l'epreuve ? »
    seule a l'ecran pendant une demi-seconde). On calcule donc d'abord combien
    de fragments sont necessaires, puis on vise cette largeur-la.
    """
    words = text.split()
    if not words:
        return []

    total = len(text.strip())
    count = max(1, -(-total // max_chars))  # division entiere arrondie au-dessus
    target = total / count

    fragments: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        remaining = len(words) - words.index(word)
        too_long = len(candidate) > max_chars
        past_target = len(current) >= target and len(candidate) > target
        if current and (too_long or (past_target and remaining > 0)):
            fragments.append(current)
            current = word
        else:
            current = candidate
    if current:
        fragments.append(current)

    # Securite : une derniere ligne tres courte rejoint la precedente si la
    # fusion tient dans la largeur.
    if len(fragments) > 1 and len(fragments[-1]) < max_chars // 3:
        merged = f"{fragments[-2]} {fragments[-1]}"
        if len(merged) <= max_chars + max_chars // 3:
            fragments[-2:] = [merged]

    return fragments


def cues_for_scene(
    text: str, *, start: float, duration: float, first_index: int, max_chars: int = MAX_CHARS
) -> list[Cue]:
    """Repartit les fragments d'une scene sur sa duree mesuree."""
    fragments = split_text(text, max_chars)
    if not fragments or duration <= 0:
        return []

    total_chars = sum(len(fragment) for fragment in fragments)
    cues: list[Cue] = []
    cursor = start

    for offset, fragment in enumerate(fragments):
        share = len(fragment) / total_chars if total_chars else 1 / len(fragments)
        span = max(duration * share, MIN_FRAGMENT_SECONDS)
        end = min(cursor + span, start + duration)
        # Le dernier fragment ferme exactement sur la fin de la scene : pas de
        # derive cumulee au fil des scenes.
        if offset == len(fragments) - 1:
            end = start + duration
        cues.append(
            Cue(
                index=first_index + offset,
                start=round(cursor, 3),
                end=round(end, 3),
                text=fragment,
            )
        )
        cursor = end

    return cues


def _timestamp(seconds: float, *, comma: bool) -> str:
    hours, rest = divmod(max(seconds, 0.0), 3600)
    minutes, secs = divmod(rest, 60)
    whole = int(secs)
    millis = int(round((secs - whole) * 1000))
    if millis == 1000:  # Arrondi qui deborde sur la seconde suivante.
        whole, millis = whole + 1, 0
    separator = "," if comma else "."
    return f"{int(hours):02d}:{int(minutes):02d}:{whole:02d}{separator}{millis:03d}"


def to_srt(cues: list[Cue]) -> str:
    """Format SRT, lu par FFmpeg comme par les plateformes."""
    blocks = [
        f"{cue.index}\n"
        f"{_timestamp(cue.start, comma=True)} --> {_timestamp(cue.end, comma=True)}\n"
        f"{cue.text}\n"
        for cue in cues
    ]
    return "\n".join(blocks)


def to_vtt(cues: list[Cue]) -> str:
    """Format WebVTT, lu par les navigateurs."""
    blocks = [
        f"{_timestamp(cue.start, comma=False)} --> {_timestamp(cue.end, comma=False)}\n"
        f"{cue.text}\n"
        for cue in cues
    ]
    return "WEBVTT\n\n" + "\n".join(blocks)

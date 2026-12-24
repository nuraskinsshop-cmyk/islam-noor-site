"""Sous-titres cales sur la voix.

Le calage est exact au niveau de la scene : chaque piste est mesuree avec
ffprobe, donc une scene commence et finit a la milliseconde pres. A
l'interieur d'une scene, le texte est decoupe en fragments et reparti au
prorata du nombre de caracteres — c'est une approximation, assumee, et
largement suffisante pour des fragments de deux a trois secondes. Un calage
mot a mot demanderait une transcription forcee ; ce n'est pas necessaire ici.
"""

import unicodedata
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


def visual_length(text: str) -> int:
    """Largeur approximative en caracteres, diacritiques exclus.

    Les signes arabes (harakat, sukun, shadda) sont des marques combinantes :
    elles comptent dans `len()` sans occuper de largeur. Les compter coupait
    les versets en lignes bien trop courtes.
    """
    return sum(1 for char in text if unicodedata.category(char) != "Mn")


def split_text(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    """Decoupe sur les mots, en fragments de longueur comparable.

    Un remplissage glouton produit une derniere ligne orpheline (« l'epreuve ? »
    seule a l'ecran pendant une demi-seconde). On calcule donc d'abord combien
    de fragments sont necessaires, puis on vise cette largeur-la.
    """
    words = text.split()
    if not words:
        return []

    total = visual_length(text.strip())
    count = max(1, -(-total // max_chars))  # division entiere arrondie au-dessus
    target = total / count

    fragments: list[str] = []
    current = ""
    for index, word in enumerate(words):
        candidate = f"{current} {word}".strip()
        remaining = len(words) - index
        too_long = visual_length(candidate) > max_chars
        past_target = visual_length(current) >= target and visual_length(candidate) > target
        if current and (too_long or (past_target and remaining > 0)):
            fragments.append(current)
            current = word
        else:
            current = candidate
    if current:
        fragments.append(current)

    # Securite : une derniere ligne tres courte rejoint la precedente si la
    # fusion tient dans la largeur.
    if len(fragments) > 1 and visual_length(fragments[-1]) < max_chars // 3:
        merged = f"{fragments[-2]} {fragments[-1]}"
        if visual_length(merged) <= max_chars + max_chars // 3:
            fragments[-2:] = [merged]

    return fragments


def cues_for_scene(
    text: str, *, start: float, duration: float, first_index: int, max_chars: int = MAX_CHARS
) -> list[Cue]:
    """Repartit les fragments d'une scene sur sa duree mesuree."""
    fragments = split_text(text, max_chars)
    if not fragments or duration <= 0:
        return []

    total_chars = sum(visual_length(fragment) for fragment in fragments)
    cues: list[Cue] = []
    cursor = start

    for offset, fragment in enumerate(fragments):
        share = visual_length(fragment) / total_chars if total_chars else 1 / len(fragments)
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


# --- Format ASS, pour l'incrustation -------------------------------------
#
# FFmpeg incruste via libass, qui gere la liaison des lettres arabes et le
# sens d'ecriture. Un SRT incruste perdrait la mise en forme ; un ASS la porte.

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, \
Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, \
BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Narration,{narration_font},{narration_size},&H00FFFFFF,&H00000000,\
&H96000000,0,0,0,0,100,100,0,0,1,3,2,2,80,80,{narration_margin},1
Style: Verset,{arabic_font},{arabic_size},&H00EAF2EF,&H00000000,&H64000000,\
0,0,0,0,100,100,0,0,1,3,2,5,80,80,0,1
Style: Reference,{narration_font},{reference_size},&H00A8D5C7,&H00000000,\
&H00000000,0,0,0,0,100,100,0,0,1,2,0,8,90,90,{reference_margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _ass_time(seconds: float) -> str:
    hours, rest = divmod(max(seconds, 0.0), 3600)
    minutes, secs = divmod(rest, 60)
    whole = int(secs)
    centis = int(round((secs - whole) * 100))
    if centis == 100:
        whole, centis = whole + 1, 0
    return f"{int(hours)}:{int(minutes):02d}:{whole:02d}.{centis:02d}"


def _ass_escape(text: str) -> str:
    """Neutralise ce que libass interpreterait comme une commande."""
    return text.replace("\\", "\u29f5").replace("{", "(").replace("}", ")").strip()


def wrap_lines(text: str, max_chars: int) -> str:
    """Coupe en lignes pour l'ecran, avec le retour a la ligne d'ASS."""
    return "\\N".join(split_text(text, max_chars))


@dataclass(slots=True)
class ScreenText:
    """Un texte affiche sur toute une scene : verset arabe et sa reference."""

    start: float
    end: float
    arabic: str | None
    reference: str | None


def to_ass(
    cues: list[Cue],
    *,
    screen_texts: list[ScreenText] | None = None,
    width: int = 1080,
    height: int = 1920,
    narration_font: str = "DejaVu Sans",
    arabic_font: str = "Amiri",
) -> str:
    """Fichier ASS complet : narration en bas, verset arabe en haut."""
    header = ASS_HEADER.format(
        width=width,
        height=height,
        narration_font=narration_font,
        arabic_font=arabic_font,
        narration_size=round(height * 0.030),
        # Calibre a l'oeil contre la narration : Amiri reserve beaucoup de
        # hauteur d'em aux diacritiques et rend donc plus petit qu'une police
        # latine a taille egale.
        arabic_size=round(height * 0.090),
        reference_size=round(height * 0.022),
        narration_margin=round(height * 0.14),
        arabic_margin=round(height * 0.18),
        reference_margin=round(height * 0.15),
    )

    lines: list[str] = []
    for item in screen_texts or []:
        if item.arabic:
            lines.append(
                f"Dialogue: 0,{_ass_time(item.start)},{_ass_time(item.end)},Verset,,0,0,0,,"
                f"{wrap_lines(_ass_escape(item.arabic), 26)}"
            )
        if item.reference:
            lines.append(
                f"Dialogue: 0,{_ass_time(item.start)},{_ass_time(item.end)},Reference,,0,0,0,,"
                f"{_ass_escape(item.reference)}"
            )

    for cue in cues:
        lines.append(
            f"Dialogue: 1,{_ass_time(cue.start)},{_ass_time(cue.end)},Narration,,0,0,0,,"
            f"{_ass_escape(cue.text)}"
        )

    return header + "\n".join(lines) + "\n"

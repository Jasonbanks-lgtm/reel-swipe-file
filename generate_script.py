"""
Generiert ein neues Reel-Skript für ein Immobilien-Exposé (PDF), basierend auf
Stil/Struktur (Transkript + Shotlist) eines bereits transkribierten Reels.

Nutzung:
    python generate_script.py <video_id> <pfad_zum_expose.pdf>
"""

import json
import os
import sys
from pathlib import Path

from anthropic import Anthropic
from pydantic import BaseModel
from pypdf import PdfReader

import db
from paths import GENERATED_SCRIPTS_DIR

MODEL = "claude-opus-4-7"


class ShotScript(BaseModel):
    shot: int
    text: str


class ReelScript(BaseModel):
    shots: list[ShotScript]


def extract_pdf_text(filepath: Path) -> str:
    reader = PdfReader(str(filepath))
    return "\n".join(page.extract_text() or "" for page in reader.pages).strip()


DATENBLATT_LABELS = [
    ("address", "Adresse"),
    ("living_area", "Wohnfläche"),
    ("plot_area", "Grundstücksfläche"),
    ("rooms", "Zimmeranzahl"),
    ("year_built", "Baujahr"),
    ("price", "Kaufpreis"),
    ("features", "Ausstattung/Besonderheiten"),
    ("location_description", "Lagebeschreibung"),
    ("notes", "Sonstige Anmerkungen"),
]


def build_expose_text(customer: dict) -> str:
    """Wandelt das vom Kunden ausgefüllte Datenblatt in einen Exposé-Text um,
    ergänzt um den Text eines optional hochgeladenen Exposé-PDFs."""
    lines = [f"Immobilien-Datenblatt für Kunde '{customer['name']}':", ""]
    for field, label in DATENBLATT_LABELS:
        value = (customer.get(field) or "").strip()
        if value:
            lines.append(f"{label}: {value}")

    expose_pdf_path = customer.get("expose_pdf_path")
    if expose_pdf_path and Path(expose_pdf_path).exists():
        pdf_text = extract_pdf_text(Path(expose_pdf_path))
        if pdf_text:
            lines.append("")
            lines.append("Zusätzliche Informationen aus dem hochgeladenen Exposé:")
            lines.append(pdf_text)

    return "\n".join(lines).strip()


def generate_script(
    reference_transcript: str,
    reference_shotlist: list[dict],
    expose_text: str,
    api_key: str | None = None,
) -> ReelScript:
    # ohne api_key liest der Client ANTHROPIC_API_KEY aus der Umgebung
    client = Anthropic(api_key=api_key) if api_key else Anthropic()

    shotlist_summary = "\n".join(
        f"Shot {s['shot']}: {s['duration']}s" for s in reference_shotlist
    )

    system = (
        "Du bist ein Social-Media-Texter für Immobilienmakler. Du bekommst das "
        "Transkript und die Shotlist (Timing pro Shot) eines erfolgreichen "
        "Instagram-Reels als Stil- und Strukturvorlage. Schreibe ein NEUES "
        "Skript für eine andere Immobilie (aus einem Exposé), das dieselbe "
        "Anzahl Shots und ein ähnliches Timing/Tonfall wie die Vorlage hat, "
        "aber inhaltlich die Immobilie aus dem Exposé beschreibt."
    )

    messages = [
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": (
                        f"Referenz-Transkript:\n{reference_transcript}\n\n"
                        f"Referenz-Shotlist (Anzahl Shots & Timing):\n{shotlist_summary}\n\n"
                        "Nutze diese Vorlage nur für Stil, Tonfall und Shot-Struktur."
                    ),
                    "cache_control": {"type": "ephemeral"},
                },
                {
                    "type": "text",
                    "text": (
                        f"Exposé der neuen Immobilie:\n{expose_text}\n\n"
                        f"Erzeuge ein Skript mit genau {len(reference_shotlist)} Shots "
                        "(gleiche Shot-Nummern wie die Referenz-Shotlist), das die "
                        "Immobilie aus dem Exposé bewirbt."
                    ),
                },
            ],
        }
    ]

    result = client.messages.parse(
        model=MODEL,
        max_tokens=2048,
        system=system,
        messages=messages,
        output_format=ReelScript,
    )
    return result.parsed_output


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Nutzung: python generate_script.py <video_id> <pfad_zum_expose.pdf>")
        sys.exit(1)

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Fehler: Umgebungsvariable ANTHROPIC_API_KEY ist nicht gesetzt.")
        sys.exit(1)

    video_id = int(sys.argv[1])
    expose_path = Path(sys.argv[2])

    if not expose_path.exists():
        print(f"Datei nicht gefunden: {expose_path}")
        sys.exit(1)

    video = db.get_video(video_id)
    if video is None:
        print(f"Kein DB-Eintrag mit id={video_id} gefunden.")
        sys.exit(1)

    if not video["transcript"] or not video["shotlist"]:
        print(f"Video id={video_id} hat noch kein Transkript und/oder keine Shotlist.")
        sys.exit(1)

    reference_shotlist = json.loads(video["shotlist"])

    print(f"Lese Exposé '{expose_path.name}'...")
    expose_text = extract_pdf_text(expose_path)

    print(f"Generiere Skript basierend auf video_id={video_id} ({MODEL})...")
    script = generate_script(video["transcript"], reference_shotlist, expose_text)

    GENERATED_SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = GENERATED_SCRIPTS_DIR / f"script_from_{video_id}_{expose_path.stem}.json"
    out_path.write_text(script.model_dump_json(indent=2, exclude_none=True), encoding="utf-8")

    print("\n--- Neues Skript ---")
    for shot in script.shots:
        print(f"  Shot {shot.shot}: {shot.text}")

    print(f"\nGespeichert unter: {out_path}")

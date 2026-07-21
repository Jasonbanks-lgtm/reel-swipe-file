"""
Transkribiert eine heruntergeladene Video-Datei mit Whisper und schreibt
das Ergebnis in die "transcript"-Spalte des zugehörigen DB-Eintrags.

Nutzung:
    python transcribe.py <video_id> <pfad_zur_datei.mp4>
"""

import sys
from pathlib import Path

import whisper

import db

MODEL_SIZE = "base"  # tiny, base, small, medium, large


def transcribe_file(filepath: Path) -> str:
    model = whisper.load_model(MODEL_SIZE)
    result = model.transcribe(str(filepath))
    return result["text"].strip()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Nutzung: python transcribe.py <video_id> <pfad_zur_datei.mp4>")
        sys.exit(1)

    video_id = int(sys.argv[1])
    filepath = Path(sys.argv[2])

    if not filepath.exists():
        print(f"Datei nicht gefunden: {filepath}")
        sys.exit(1)

    video = db.get_video(video_id)
    if video is None:
        print(f"Kein DB-Eintrag mit id={video_id} gefunden.")
        sys.exit(1)

    print(f"Transkribiere '{filepath.name}' mit Whisper-Modell '{MODEL_SIZE}'...")
    transcript = transcribe_file(filepath)

    db.update_transcript(video_id, transcript)

    print("\n--- Transkript ---")
    print(transcript)
    print(f"\nGespeichert in DB für video_id={video_id}.")

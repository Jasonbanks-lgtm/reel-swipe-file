"""
Erkennt Schnitte (Shot-Boundaries) in einem Video per ffmpeg-Szenenerkennung,
extrahiert pro Shot ein Vorschaubild und schreibt die Shotlist (JSON) in die
"shotlist"-Spalte des zugehörigen DB-Eintrags.

Nutzung:
    python shots.py <video_id> <pfad_zur_datei.mp4> [scene_threshold]

scene_threshold: 0.0-1.0, Standard 0.4. Kleinerer Wert = mehr erkannte Schnitte.
"""

import json
import re
import sys
from pathlib import Path

import ffmpeg

import db
from paths import THUMBNAILS_DIR

DEFAULT_THRESHOLD = 0.4


def get_duration(filepath: Path) -> float:
    probe = ffmpeg.probe(str(filepath))
    return float(probe["format"]["duration"])


def detect_cut_timestamps(filepath: Path, threshold: float) -> list[float]:
    """Gibt die Zeitstempel (Sekunden) zurück, an denen ffmpeg einen
    Szenenwechsel erkannt hat."""
    process = (
        ffmpeg.input(str(filepath))
        .filter("select", f"gt(scene,{threshold})")
        .filter("showinfo")
        .output("-", format="null")
        .global_args("-loglevel", "info")
        .run(capture_stdout=True, capture_stderr=True)
    )
    stderr_output = process[1].decode("utf-8", errors="ignore")

    timestamps = [
        float(match)
        for match in re.findall(r"pts_time:([\d.]+)", stderr_output)
    ]
    return sorted(set(timestamps))


def build_shotlist(cut_timestamps: list[float], duration: float) -> list[dict]:
    boundaries = [0.0] + cut_timestamps + [duration]
    shots = []
    for i in range(len(boundaries) - 1):
        start, end = boundaries[i], boundaries[i + 1]
        if end - start < 0.1:  # zu kurze/doppelte Schnitte ignorieren
            continue
        shots.append(
            {
                "shot": len(shots) + 1,
                "start": round(start, 2),
                "end": round(end, 2),
                "duration": round(end - start, 2),
            }
        )
    return shots


def extract_thumbnail(filepath: Path, video_id: int, shot: dict) -> str:
    out_dir = THUMBNAILS_DIR / str(video_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"shot_{shot['shot']:02d}.jpg"

    mid_time = shot["start"] + shot["duration"] / 2
    (
        ffmpeg.input(str(filepath), ss=mid_time)
        .output(str(out_path), vframes=1)
        .overwrite_output()
        .run(capture_stdout=True, capture_stderr=True)
    )
    return str(out_path)


def analyze_shots(video_id: int, filepath: Path, threshold: float = DEFAULT_THRESHOLD) -> list[dict]:
    duration = get_duration(filepath)
    cut_timestamps = detect_cut_timestamps(filepath, threshold)
    shots = build_shotlist(cut_timestamps, duration)

    for shot in shots:
        thumbnail_path = extract_thumbnail(filepath, video_id, shot)
        shot["thumbnail"] = thumbnail_path

    return shots


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        print("Nutzung: python shots.py <video_id> <pfad_zur_datei.mp4> [scene_threshold]")
        sys.exit(1)

    video_id = int(sys.argv[1])
    filepath = Path(sys.argv[2])
    threshold = float(sys.argv[3]) if len(sys.argv) == 4 else DEFAULT_THRESHOLD

    if not filepath.exists():
        print(f"Datei nicht gefunden: {filepath}")
        sys.exit(1)

    video = db.get_video(video_id)
    if video is None:
        print(f"Kein DB-Eintrag mit id={video_id} gefunden.")
        sys.exit(1)

    print(f"Analysiere Shots in '{filepath.name}' (threshold={threshold})...")
    shots = analyze_shots(video_id, filepath, threshold)

    db.update_shotlist(video_id, json.dumps(shots, ensure_ascii=False))

    print(f"\n{len(shots)} Shots erkannt:")
    for shot in shots:
        print(
            f"  Shot {shot['shot']}: {shot['start']}s - {shot['end']}s "
            f"({shot['duration']}s) -> {shot['thumbnail']}"
        )

    print(f"\nShotlist gespeichert in DB für video_id={video_id}.")

"""
Streamlit-Oberfläche für das Reel-Swipe-File-Tool: Reels herunterladen,
transkribieren, Shots analysieren und Skripte aus Exposés generieren.

Start lokal:
    streamlit run app.py
"""

import json
import os
import sys
from typing import Callable

import streamlit as st
import whisper
import whisper.transcribe  # noqa: F401 - stellt sicher, dass das Submodul geladen ist

import db
import download
import generate_script
import shots
import transcribe

st.set_page_config(page_title="Reel Swipe File", layout="wide")


def get_secret(key: str) -> str | None:
    """Liest zuerst aus Umgebungsvariablen (z.B. Railway), sonst aus
    .streamlit/secrets.toml (lokal). st.secrets wirft einen Fehler, wenn gar
    keine secrets.toml existiert, daher hier defensiv abgefangen."""
    value = os.environ.get(key)
    if value:
        return value
    try:
        return st.secrets.get(key)
    except Exception:
        return None


def check_password() -> bool:
    expected = get_secret("APP_PASSWORD")
    if not expected:
        st.error(
            "Kein APP_PASSWORD konfiguriert. Bitte in .streamlit/secrets.toml "
            "oder als Umgebungsvariable setzen."
        )
        st.stop()

    if st.session_state.get("authenticated"):
        return True

    st.title("🔒 Reel Swipe File")
    pw = st.text_input("Passwort", type="password")
    if st.button("Anmelden"):
        if pw == expected:
            st.session_state["authenticated"] = True
            st.rerun()
        else:
            st.error("Falsches Passwort.")
    return False


@st.cache_resource
def get_whisper_model():
    return whisper.load_model(transcribe.MODEL_SIZE)


class _ProgressTqdm:
    """Ersetzt whisper's internen tqdm-Fortschrittsbalken, um den Fortschritt
    (0.0-1.0) an eine Streamlit-Progressbar weiterzureichen."""

    def __init__(self, *args, total=None, disable=False, **kwargs):
        self.total = total
        self.n = 0
        self.disable = disable

    def update(self, n=1):
        self.n += n
        if not self.disable and self.total and _ProgressTqdm.callback:
            _ProgressTqdm.callback(min(self.n / self.total, 1.0))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def set_description(self, *args, **kwargs):
        pass

    callback: Callable[[float], None] | None = None


def transcribe_with_cache(filepath, progress_callback: Callable[[float], None] | None = None) -> str:
    model = get_whisper_model()
    whisper_transcribe_module = sys.modules["whisper.transcribe"]

    original_tqdm = whisper_transcribe_module.tqdm.tqdm
    if progress_callback:
        _ProgressTqdm.callback = progress_callback
        whisper_transcribe_module.tqdm.tqdm = _ProgressTqdm
    try:
        result = model.transcribe(str(filepath), verbose=False)
    finally:
        whisper_transcribe_module.tqdm.tqdm = original_tqdm

    return result["text"].strip()


def get_anthropic_api_key() -> str | None:
    return get_secret("ANTHROPIC_API_KEY")


def render_download_tab():
    st.header("Reel herunterladen")
    url = st.text_input("Instagram-Reel-URL")
    if st.button("Herunterladen", type="primary") and url:
        with st.spinner("Lade Reel herunter..."):
            try:
                filepath, video_id = download.download_reel(url)
            except Exception as e:
                st.error(f"Download fehlgeschlagen: {e}")
                return
        st.success(f"Heruntergeladen als video_id={video_id}: {filepath.name}")
        st.session_state["last_video_id"] = video_id
        st.session_state["last_filepath"] = str(filepath)

    if "last_video_id" in st.session_state:
        video_id = st.session_state["last_video_id"]
        filepath = st.session_state["last_filepath"]
        st.divider()
        st.write(f"Nächste Schritte für video_id={video_id}:")
        col1, col2 = st.columns(2)
        with col1:
            if st.button("Transkribieren"):
                progress_bar = st.progress(0, text="Transkribiere mit Whisper... 0%")

                def update_progress(frac: float):
                    progress_bar.progress(frac, text=f"Transkribiere mit Whisper... {int(frac * 100)}%")

                transcript = transcribe_with_cache(filepath, progress_callback=update_progress)
                db.update_transcript(video_id, transcript)
                progress_bar.progress(1.0, text="Fertig (100%)")
                st.success("Transkript gespeichert.")
                st.text_area("Transkript", transcript, height=200)
        with col2:
            if st.button("Shots analysieren"):
                with st.spinner("Analysiere Shots..."):
                    detected_shots = shots.analyze_shots(video_id, filepath)
                    db.update_shotlist(video_id, json.dumps(detected_shots, ensure_ascii=False))
                st.success(f"{len(detected_shots)} Shots erkannt.")


def render_library_tab():
    st.header("Bibliothek")
    videos = db.list_videos()
    if not videos:
        st.info("Noch keine Videos vorhanden.")
        return

    for video in videos:
        title = f"#{video['id']} — {video['account_name'] or 'unbekannt'}"
        with st.expander(title):
            st.write(video["video_url"])
            st.caption(f"Erstellt: {video['created_at']}")

            if video["transcript"]:
                st.text_area("Transkript", video["transcript"], height=150, key=f"t_{video['id']}")
            else:
                st.info("Noch kein Transkript.")

            if video["shotlist"]:
                shotlist = json.loads(video["shotlist"])
                st.write(f"{len(shotlist)} Shots:")
                cols = st.columns(min(len(shotlist), 5))
                for i, shot in enumerate(shotlist):
                    with cols[i % len(cols)]:
                        if os.path.exists(shot.get("thumbnail", "")):
                            st.image(shot["thumbnail"], caption=f"Shot {shot['shot']} ({shot['duration']}s)")
                        else:
                            st.write(f"Shot {shot['shot']} ({shot['duration']}s)")
            else:
                st.info("Noch keine Shotlist.")


def render_generate_tab():
    st.header("Skript aus Exposé generieren")

    videos = [v for v in db.list_videos() if v["transcript"] and v["shotlist"]]
    if not videos:
        st.info("Es gibt noch kein Video mit Transkript und Shotlist als Vorlage.")
        return

    options = {f"#{v['id']} — {v['account_name']}": v["id"] for v in videos}
    selected_label = st.selectbox("Vorlage-Reel", list(options.keys()))
    video_id = options[selected_label]

    uploaded_pdf = st.file_uploader("Exposé (PDF)", type="pdf")

    if st.button("Skript generieren", type="primary") and uploaded_pdf:
        api_key = get_anthropic_api_key()
        if not api_key:
            st.error("Kein ANTHROPIC_API_KEY konfiguriert (secrets.toml oder Umgebungsvariable).")
            return

        video = db.get_video(video_id)
        reference_shotlist = json.loads(video["shotlist"])

        with st.spinner("Lese Exposé..."):
            tmp_path = generate_script.GENERATED_SCRIPTS_DIR
            tmp_path.mkdir(parents=True, exist_ok=True)
            pdf_path = tmp_path / uploaded_pdf.name
            pdf_path.write_bytes(uploaded_pdf.getvalue())
            expose_text = generate_script.extract_pdf_text(pdf_path)

        with st.spinner("Generiere Skript..."):
            try:
                script = generate_script.generate_script(
                    video["transcript"], reference_shotlist, expose_text, api_key=api_key
                )
            except Exception as e:
                st.error(f"Generierung fehlgeschlagen: {e}")
                return

        st.success("Skript generiert:")
        for shot in script.shots:
            st.text_area(f"Shot {shot.shot}", shot.text, height=100, key=f"gen_{shot.shot}")

        st.download_button(
            "Als JSON herunterladen",
            data=script.model_dump_json(indent=2, exclude_none=True),
            file_name=f"script_from_{video_id}_{pdf_path.stem}.json",
            mime="application/json",
        )


def main():
    if not check_password():
        return

    db.init_db()

    tab1, tab2, tab3 = st.tabs(["Reel herunterladen", "Bibliothek", "Skript generieren"])
    with tab1:
        render_download_tab()
    with tab2:
        render_library_tab()
    with tab3:
        render_generate_tab()


if __name__ == "__main__":
    main()

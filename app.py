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
from paths import CUSTOMER_UPLOADS_DIR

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


def get_app_base_url() -> str:
    return get_secret("APP_BASE_URL") or "https://reel-swipe-file-production-49d4.up.railway.app"


def render_public_datenblatt_form(token: str):
    customer = db.get_customer_by_token(token)
    if customer is None:
        st.error("Ungültiger Link.")
        return

    st.title(f"Immobilien-Datenblatt: {customer['name']}")
    st.write(
        "Bitte fülle die folgenden Angaben zu deiner Immobilie aus. Falls du "
        "bereits ein Exposé als PDF hast, kannst du es unten zusätzlich hochladen."
    )

    if customer["filled_at"]:
        st.info(
            "Deine Angaben wurden bereits übermittelt. Du kannst sie hier bei "
            "Bedarf aktualisieren und erneut absenden."
        )

    with st.form("datenblatt_form"):
        address = st.text_input("Adresse", value=customer.get("address") or "")
        col1, col2 = st.columns(2)
        with col1:
            living_area = st.text_input("Wohnfläche (m²)", value=customer.get("living_area") or "")
            rooms = st.text_input("Zimmeranzahl", value=customer.get("rooms") or "")
            price = st.text_input("Kaufpreis", value=customer.get("price") or "")
        with col2:
            plot_area = st.text_input("Grundstücksfläche (m²)", value=customer.get("plot_area") or "")
            year_built = st.text_input("Baujahr", value=customer.get("year_built") or "")

        features = st.text_area(
            "Ausstattung/Besonderheiten", value=customer.get("features") or "", height=100
        )
        location_description = st.text_area(
            "Lagebeschreibung", value=customer.get("location_description") or "", height=100
        )
        notes = st.text_area("Sonstige Anmerkungen", value=customer.get("notes") or "", height=80)

        uploaded_pdf = st.file_uploader("Exposé (PDF) — optional", type="pdf")

        submitted = st.form_submit_button("Absenden", type="primary")

    if submitted:
        expose_pdf_path = customer.get("expose_pdf_path")
        if uploaded_pdf is not None:
            CUSTOMER_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
            pdf_path = CUSTOMER_UPLOADS_DIR / f"{customer['id']}_{uploaded_pdf.name}"
            pdf_path.write_bytes(uploaded_pdf.getvalue())
            expose_pdf_path = str(pdf_path)

        db.update_customer_datenblatt(
            customer["id"],
            address=address,
            living_area=living_area,
            plot_area=plot_area,
            rooms=rooms,
            year_built=year_built,
            price=price,
            features=features,
            location_description=location_description,
            notes=notes,
            expose_pdf_path=expose_pdf_path,
        )
        st.success("Danke! Deine Angaben wurden gespeichert.")
        st.balloons()


def render_customers_tab():
    st.header("Kunden")

    existing_customers = db.list_customers()

    with st.expander("Neuen Kunden anlegen", expanded=not existing_customers):
        name = st.text_input("Kundenname", key="new_customer_name")
        if st.button("Anlegen", key="create_customer_btn") and name:
            customer = db.create_customer(name)
            link = f"{get_app_base_url()}/?token={customer['token']}"
            st.success(f"Kunde '{name}' angelegt.")
            st.code(link)
            st.caption(
                "Schick diesen Link an den Kunden, damit er sein Datenblatt "
                "ausfüllen kann (kein Passwort nötig)."
            )

    st.divider()

    if not existing_customers:
        st.info("Noch keine Kunden vorhanden.")
        return

    for customer in existing_customers:
        status = "✅ Datenblatt ausgefüllt" if customer["filled_at"] else "⏳ Noch offen"
        with st.expander(f"{customer['name']} — {status}"):
            link = f"{get_app_base_url()}/?token={customer['token']}"
            st.code(link)

            if customer["filled_at"]:
                for field, label in generate_script.DATENBLATT_LABELS:
                    value = customer.get(field)
                    if value:
                        st.write(f"**{label}:** {value}")
                if customer["expose_pdf_path"]:
                    st.caption(f"Hochgeladenes Exposé: {os.path.basename(customer['expose_pdf_path'])}")
            else:
                st.info("Kunde hat das Datenblatt noch nicht ausgefüllt.")

            customer_scripts = db.list_scripts_for_customer(customer["id"])
            if customer_scripts:
                st.write(f"{len(customer_scripts)} generierte(s) Skript(e):")
                for s in customer_scripts:
                    script_data = json.loads(s["script_json"])
                    with st.expander(f"Skript vom {s['created_at']}", expanded=False):
                        for shot in script_data["shots"]:
                            st.write(f"**Shot {shot['shot']}:** {shot['text']}")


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
    st.header("Skript aus Kunden-Datenblatt generieren")

    videos = [v for v in db.list_videos() if v["transcript"] and v["shotlist"]]
    if not videos:
        st.info("Es gibt noch kein Video mit Transkript und Shotlist als Vorlage.")
        return

    filled_customers = [c for c in db.list_customers() if c["filled_at"]]
    if not filled_customers:
        st.info(
            "Es gibt noch keinen Kunden mit ausgefülltem Datenblatt. Lege im "
            "Tab 'Kunden' einen Kunden an und schick ihm den Link."
        )
        return

    options = {f"#{v['id']} — {v['account_name']}": v["id"] for v in videos}
    selected_label = st.selectbox("Vorlage-Reel", list(options.keys()))
    video_id = options[selected_label]

    customer_options = {c["name"]: c["id"] for c in filled_customers}
    selected_customer_label = st.selectbox("Kunde", list(customer_options.keys()))
    customer_id = customer_options[selected_customer_label]

    if st.button("Skript generieren", type="primary"):
        api_key = get_anthropic_api_key()
        if not api_key:
            st.error("Kein ANTHROPIC_API_KEY konfiguriert (secrets.toml oder Umgebungsvariable).")
            return

        video = db.get_video(video_id)
        customer = db.get_customer(customer_id)
        reference_shotlist = json.loads(video["shotlist"])

        with st.spinner("Baue Exposé-Text aus Datenblatt..."):
            expose_text = generate_script.build_expose_text(customer)

        with st.spinner("Generiere Skript..."):
            try:
                script = generate_script.generate_script(
                    video["transcript"], reference_shotlist, expose_text, api_key=api_key
                )
            except Exception as e:
                st.error(f"Generierung fehlgeschlagen: {e}")
                return

        db.add_script(customer_id, video_id, script.model_dump_json(exclude_none=True))

        st.success("Skript generiert:")
        for shot in script.shots:
            st.text_area(f"Shot {shot.shot}", shot.text, height=100, key=f"gen_{shot.shot}")

        st.download_button(
            "Als JSON herunterladen",
            data=script.model_dump_json(indent=2, exclude_none=True),
            file_name=f"script_{customer['name']}_{video_id}.json",
            mime="application/json",
        )


def main():
    db.init_db()

    token = st.query_params.get("token")
    if token:
        render_public_datenblatt_form(token)
        return

    if not check_password():
        return

    tab1, tab2, tab3, tab4 = st.tabs(
        ["Reel herunterladen", "Bibliothek", "Kunden", "Skript generieren"]
    )
    with tab1:
        render_download_tab()
    with tab2:
        render_library_tab()
    with tab3:
        render_customers_tab()
    with tab4:
        render_generate_tab()


if __name__ == "__main__":
    main()

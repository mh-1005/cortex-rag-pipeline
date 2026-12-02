import html
import io
import re

import streamlit as st

from rag import answer
from snowflake_conn import get_connection

MAX_UPLOAD_MB = 20
ALL_DOCUMENTS = "All documents"
SUGGESTIONS = [
    "Summarise the main ideas",
    "What problem does this solve?",
    "What are the key limitations?",
]

STYLE = """
<style>
#MainMenu, footer {visibility: hidden;}
.block-container {max-width: 820px; padding-top: 3rem;}
h1 {font-weight: 650; letter-spacing: -0.03em; margin-bottom: 0;}
.subtitle {color: #78716C; margin-bottom: 2rem;}
.chip {
    display: inline-block; margin: 6px 6px 0 0; padding: 2px 10px;
    border-radius: 999px; background: #EEF2FF; color: #4338CA; font-size: 0.8rem;
}
.passage {
    border-left: 3px solid #C7D2FE; padding: 4px 12px; margin: 4px 0 14px;
    color: #57534E; font-size: 0.88rem; white-space: pre-wrap;
}
.passage-title {font-size: 0.85rem; font-weight: 600; color: #44403C;}
</style>
"""

st.set_page_config(page_title="PDF Q&A", layout="centered")
st.markdown(STYLE, unsafe_allow_html=True)


@st.cache_resource
def connection():
    return get_connection()


@st.cache_data(ttl=60)
def list_documents():
    rows = connection().cursor().execute(
        "SELECT DISTINCT doc_title, file_name FROM CHUNKS ORDER BY doc_title"
    ).fetchall()
    return {title: file_name for title, file_name in rows}


def safe_file_name(name):
    # Lowercase letters, digits and underscores only, so the name is safe inside SQL
    stem = re.sub(r"[^a-z0-9]+", "_", name.lower().removesuffix(".pdf")).strip("_")
    return f"{stem or 'document'}.pdf"


def upload_pdf(uploaded_file):
    name = safe_file_name(uploaded_file.name)
    cur = connection().cursor()
    cur.execute(
        f"PUT 'file://{name}' @DOCS_STAGE AUTO_COMPRESS = FALSE OVERWRITE = FALSE",
        file_stream=io.BytesIO(uploaded_file.getvalue()),
    )
    status = cur.fetchone()[6]
    if status == "UPLOADED":
        cur.execute("ALTER STAGE DOCS_STAGE REFRESH")
        # Start processing now instead of waiting for the next scheduled run
        cur.execute("EXECUTE TASK PROCESS_NEW_DOCS")
    return name, status


def show_sources(sources):
    if not sources:
        return
    chips = "".join(
        f'<span class="chip">[{n}] {html.escape(s["doc_title"])} &middot; p.{s["page_number"]}</span>'
        for n, s in sources
    )
    st.markdown(chips, unsafe_allow_html=True)
    with st.expander("View passages"):
        for n, s in sources:
            st.markdown(
                f'<div class="passage-title">[{n}] {html.escape(s["doc_title"])}, page {s["page_number"]}</div>'
                f'<div class="passage">{html.escape(s["chunk_text"])}</div>',
                unsafe_allow_html=True,
            )


with st.sidebar:
    st.subheader("Library")
    documents = list_documents()
    st.caption(f"{len(documents)} documents indexed")
    choice = st.selectbox("Ask about", [ALL_DOCUMENTS, *documents.keys()])
    file_filter = None if choice == ALL_DOCUMENTS else documents[choice]

    st.divider()
    uploaded = st.file_uploader("Add a PDF", type="pdf")
    if uploaded and st.button("Upload", type="primary", use_container_width=True):
        if uploaded.size > MAX_UPLOAD_MB * 1024 * 1024:
            st.error(f"File is larger than {MAX_UPLOAD_MB} MB.")
        else:
            with st.spinner("Uploading..."):
                name, status = upload_pdf(uploaded)
            if status == "UPLOADED":
                st.success(f"Uploaded {name}. It will be searchable in a few minutes.")
            else:
                st.info(f"{name} is already in your library.")

st.title("PDF Q&A")
st.markdown(
    '<div class="subtitle">Ask anything about your documents. Every answer cites its pages.</div>',
    unsafe_allow_html=True,
)

if "messages" not in st.session_state:
    st.session_state.messages = []

if not st.session_state.messages:
    columns = st.columns(len(SUGGESTIONS))
    for column, suggestion in zip(columns, SUGGESTIONS):
        if column.button(suggestion, use_container_width=True):
            st.session_state.pending = suggestion

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        show_sources(message.get("sources"))

question = st.chat_input(f"Ask about {choice.lower() if choice == ALL_DOCUMENTS else choice}")
question = question or st.session_state.pop("pending", None)

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("Searching your documents..."):
            text, sources = answer(connection(), question, file_filter)
        st.markdown(text)
        show_sources(sources)

    st.session_state.messages.append({"role": "assistant", "content": text, "sources": sources})
    st.rerun()

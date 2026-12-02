import html
import io
import os
import re

import streamlit as st

from rag import answer
from snowflake_conn import get_connection

# Public demo: uploads off and a per-session question limit to cap cost
DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() == "true"
MAX_QUESTIONS = 15
MAX_UPLOAD_MB = 20
ALL_DOCUMENTS = "All documents"
DEFAULT_DOCUMENT = os.getenv("DEFAULT_DOCUMENT", "Attention Is All You Need")
SUGGESTIONS = [
    "Summarise the main ideas",
    "What problem does this solve?",
    "What are the key limitations?",
]
AVATARS = {"user": ":material/person:", "assistant": ":material/description:"}

STYLE = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stMarkdown, .stButton button, .stChatInput textarea {
    font-family: 'Inter', sans-serif;
}
#MainMenu, footer {visibility: hidden;}
.block-container {max-width: 780px; padding-top: 2.5rem; padding-bottom: 6rem;}

[data-testid="stChatMessageAvatarCustom"] {
    background: #FFFFFF; border: 1px solid #E4E4E7; border-radius: 8px; color: #52525B;
}
[data-testid="stChatMessage"] {background: transparent;}

.app-title {
    display: flex; align-items: center; gap: 10px;
    font-size: 2rem; font-weight: 700; letter-spacing: -0.03em; color: #18181B; margin: 0 0 0.2rem;
}
.demo-badge {
    font-size: 0.7rem; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
    color: #4338CA; background: #EEF2FF; border: 1px solid #C7D2FE;
    border-radius: 999px; padding: 2px 10px;
}
.app-subtitle {color: #71717A; font-size: 0.98rem; margin-bottom: 1.8rem;}

.sources-label {
    font-size: 0.72rem; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
    color: #A1A1AA; margin: 0.9rem 0 0.3rem;
}
.source {
    display: inline-flex; align-items: center; gap: 6px; margin: 0 6px 6px 0;
    padding: 3px 10px 3px 4px; border: 1px solid #E4E4E7; border-radius: 8px;
    background: #FFFFFF; font-size: 0.8rem; color: #3F3F46;
}
.source b {
    display: inline-block; min-width: 20px; padding: 1px 5px; border-radius: 5px;
    background: #EEF2FF; color: #4338CA; font-size: 0.72rem; text-align: center;
}
.passage-title {font-size: 0.82rem; font-weight: 600; color: #3F3F46; margin-top: 0.4rem;}
.passage {
    border-left: 2px solid #C7D2FE; padding: 2px 12px; margin: 4px 0 12px;
    color: #52525B; font-size: 0.85rem; line-height: 1.55; white-space: pre-wrap;
}

.side-label {
    font-size: 0.72rem; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
    color: #A1A1AA; margin: 0.4rem 0 0.2rem;
}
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


@st.cache_data(ttl=10)
def indexing_documents():
    # Recent uploads that have no chunks yet; older ones are treated as failed, not pending
    rows = connection().cursor().execute(
        """
        SELECT relative_path FROM DIRECTORY(@DOCS_STAGE)
        WHERE relative_path NOT IN (SELECT DISTINCT file_name FROM CHUNKS)
          AND last_modified > DATEADD('minute', -15, CURRENT_TIMESTAMP())
        """
    ).fetchall()
    return [row[0] for row in rows]


def indexing_status():
    pending = indexing_documents()
    if pending:
        for name in pending:
            st.caption(f"Indexing {name}")
        st.session_state.was_indexing = True
    elif st.session_state.pop("was_indexing", False):
        list_documents.clear()
        st.rerun(scope="app")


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
    tags = "".join(
        f'<span class="source"><b>{n}</b>{html.escape(s["doc_title"])} &middot; p. {s["page_number"]}</span>'
        for n, s in sources
    )
    st.markdown(f'<div class="sources-label">Sources</div>{tags}', unsafe_allow_html=True)
    with st.expander("Show cited passages"):
        for n, s in sources:
            st.markdown(
                f'<div class="passage-title">[{n}] {html.escape(s["doc_title"])}, page {s["page_number"]}</div>'
                f'<div class="passage">{html.escape(s["chunk_text"])}</div>',
                unsafe_allow_html=True,
            )


def sidebar():
    with st.sidebar:
        documents = list_documents()
        st.markdown('<div class="side-label">Library</div>', unsafe_allow_html=True)
        options = [ALL_DOCUMENTS, *documents.keys()]
        # Falls back to all documents if the default is not in the library
        default = options.index(DEFAULT_DOCUMENT) if DEFAULT_DOCUMENT in options else 0
        choice = st.selectbox("Scope", options, index=default, label_visibility="collapsed")

        if not DEMO_MODE:
            st.markdown('<div class="side-label">Add a document</div>', unsafe_allow_html=True)
            # Changing the key gives a fresh, empty uploader after each upload
            uploader_key = f"uploader_{st.session_state.get('uploads', 0)}"
            uploaded = st.file_uploader("PDF", type="pdf", key=uploader_key, label_visibility="collapsed")
            if uploaded and st.button("Upload and index", type="primary", use_container_width=True):
                if uploaded.size > MAX_UPLOAD_MB * 1024 * 1024:
                    st.error(f"Files must be under {MAX_UPLOAD_MB} MB.")
                else:
                    with st.spinner("Uploading"):
                        name, status = upload_pdf(uploaded)
                    st.session_state.uploads = st.session_state.get("uploads", 0) + 1
                    st.session_state.notice = (
                        f"{name} uploaded." if status == "UPLOADED" else f"{name} is already in the library."
                    )
                    indexing_documents.clear()
                    st.rerun()

            if notice := st.session_state.pop("notice", None):
                st.caption(notice)

            # Poll only while something is indexing, so the warehouse can suspend otherwise
            if indexing_documents():
                st.fragment(indexing_status, run_every=15)()

        if st.session_state.messages and st.button("New conversation", use_container_width=True):
            st.session_state.messages = []
            st.rerun()

    return choice, (None if choice == ALL_DOCUMENTS else documents[choice])


if "messages" not in st.session_state:
    st.session_state.messages = []

choice, file_filter = sidebar()

st.markdown(
    '<div class="app-title">Ask your documents <span class="demo-badge">Demo</span></div>'
    '<div class="app-subtitle">Answers come only from the documents in the library, with page citations.</div>',
    unsafe_allow_html=True,
)

if not st.session_state.messages:
    for column, suggestion in zip(st.columns(len(SUGGESTIONS)), SUGGESTIONS):
        if column.button(suggestion, use_container_width=True):
            st.session_state.pending = suggestion

for message in st.session_state.messages:
    with st.chat_message(message["role"], avatar=AVATARS[message["role"]]):
        st.markdown(message["content"])
        show_sources(message.get("sources"))

asked = sum(1 for m in st.session_state.messages if m["role"] == "user")
limit_reached = DEMO_MODE and asked >= MAX_QUESTIONS
if limit_reached:
    st.info(f"This demo allows {MAX_QUESTIONS} questions per session. Start a new session to continue.")

question = st.chat_input("Ask a question about your documents", disabled=limit_reached)
question = question or st.session_state.pop("pending", None)

if question and not limit_reached:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user", avatar=AVATARS["user"]):
        st.markdown(question)

    with st.chat_message("assistant", avatar=AVATARS["assistant"]):
        with st.spinner("Searching your documents"):
            text, sources = answer(connection(), question, file_filter)
        st.markdown(text)
        show_sources(sources)

    st.session_state.messages.append({"role": "assistant", "content": text, "sources": sources})
    st.rerun()

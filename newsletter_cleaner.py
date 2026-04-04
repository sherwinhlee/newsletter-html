"""
Newsletter Email HTML Cleaner
------------------------------
Strips email-client chrome (Gmail headers, sender/recipient metadata,
unsubscribe rows, HR/BR clutter) from a forwarded newsletter's print-mode
HTML using Claude, then renders the cleaned result and offers a print / PDF button.

Usage:
    pip install streamlit anthropic
    streamlit run newsletter_cleaner.py
"""

import re
import streamlit as st
import anthropic

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Newsletter Cleaner",
    page_icon="✂️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=DM+Serif+Display:ital@0;1&family=DM+Sans:wght@300;400;500&display=swap');

      html, body, [class*="css"] {
        font-family: 'DM Sans', sans-serif;
      }
      h1, h2, h3 {
        font-family: 'DM Serif Display', serif !important;
      }

      /* Hero bar */
      .hero {
        background: linear-gradient(135deg, #1a1a2e 0%, #16213e 60%, #0f3460 100%);
        border-radius: 16px;
        padding: 2.5rem 2rem 2rem 2rem;
        margin-bottom: 2rem;
        color: white;
      }
      .hero h1 { color: white !important; font-size: 2.4rem; margin: 0 0 .4rem 0; }
      .hero p  { color: #a8c0e8; font-size: 1.05rem; margin: 0; font-weight: 300; }

      /* Step cards */
      .step-card {
        background: #f7f9fc;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1.4rem 1.6rem;
        margin-bottom: 1rem;
      }
      .step-label {
        font-size: .72rem;
        font-weight: 600;
        letter-spacing: .12em;
        text-transform: uppercase;
        color: #0f3460;
        margin-bottom: .3rem;
      }

      /* Status badges */
      .badge-success { background:#d1fae5; color:#065f46; border-radius:6px; padding:3px 10px; font-size:.8rem; font-weight:600; }
      .badge-waiting { background:#fef3c7; color:#92400e; border-radius:6px; padding:3px 10px; font-size:.8rem; font-weight:600; }
      .badge-error   { background:#fee2e2; color:#991b1b; border-radius:6px; padding:3px 10px; font-size:.8rem; font-weight:600; }

      /* Buttons */
      div.stButton > button {
        border-radius: 9px !important;
        font-weight: 500 !important;
        font-size: .95rem !important;
        padding: .55rem 1.6rem !important;
        transition: all .2s ease;
      }
      div.stButton > button:first-child {
        background: #0f3460 !important;
        color: white !important;
        border: none !important;
      }
      div.stButton > button:first-child:hover {
        background: #16539e !important;
        transform: translateY(-1px);
        box-shadow: 0 4px 14px rgba(15,52,96,.35);
      }

      /* Preview iframe */
      .preview-frame {
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        overflow: hidden;
        box-shadow: 0 4px 24px rgba(0,0,0,.07);
      }

      /* Streamlit textarea */
      textarea { font-family: 'DM Sans', monospace !important; font-size: .85rem !important; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ── Hero ──────────────────────────────────────────────────────────────────────
st.markdown(
    """
    <div class="hero">
      <h1>✂️ Newsletter Cleaner</h1>
      <p>Strip email-client chrome from a forwarded newsletter — then print or save as PDF.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# ── LLM PROMPT (embedded) ─────────────────────────────────────────────────────
SYSTEM_PROMPT = """You are an expert HTML editor specializing in cleaning up forwarded email newsletters.
Your task is to remove email-client chrome and metadata from a printed/forwarded email HTML file while
preserving the original newsletter body content exactly.

REMOVE the following elements entirely (delete their HTML tags AND all their inner content):
1. Email client branding — e.g., Gmail logo images or any <img> / <table> row that contains an
   email-provider logo (Gmail, Outlook, Yahoo Mail, etc.).
2. Email subject / title rows — any table row or element that shows the forwarded subject line
   (e.g., "Fwd: …", "Re: …", or plain subject text) outside the newsletter body.
3. Sender and recipient metadata rows — "From:", "To:", "Cc:", "Date:", "Sent:", timestamp lines,
   and any element containing sender / recipient email addresses that are part of the email envelope
   (not part of the newsletter content itself).
4. Forwarder / sender signature blocks — personal email signatures appended above the forwarded
   message (name, title, organisation, contact details, email signature dividers like "___").
5. All <hr> (horizontal rule) elements that serve as email-section dividers.
6. Leading and trailing <br> or <div><br></div> elements that create blank space at the very top
   or bottom of the email body (immediately above or below the newsletter content).
7. Any row, cell, or block that contains an "Unsubscribe" hyperlink. Remove the entire containing
   row/block — not just the link text — so that no element capable of unsubscribing the original
   subscriber survives in the output.
8. Boilerplate email-marketing footer rows that contain only administrative links such as
   "Update Profile", "Manage Preferences", "View in browser", or similar CAN-SPAM / GDPR
   compliance links whose sole purpose is list management (not newsletter content).

KEEP (do not touch):
- All newsletter body content: text, images, tables, links, styles, and formatting that belong
  to the original newsletter or announcement.
- The <html>, <head>, <meta>, <style>, and <title> tags.
- Email-marketing platform branding that is embedded inside the newsletter design itself
  (e.g., a "Powered by Constant Contact" logo in the newsletter footer is part of the content
  and should remain unless it is in the same row/block as an Unsubscribe link).
- Any content that is genuinely informational to the newsletter reader.

OUTPUT RULES:
- Return ONLY the modified HTML. Do not include any commentary, explanation, markdown fences,
  or backticks — just the raw HTML starting with <html and ending with </html>.
- Preserve all indentation and whitespace within the newsletter body.
- Do not alter any inline styles, class names, or attributes of kept elements.
- If you are uncertain whether an element is part of the email envelope or the newsletter body,
  err on the side of keeping it.
"""

# ── Claude API call ───────────────────────────────────────────────────────────
def clean_html_with_claude(html_content: str, api_key: str) -> str:
    """Send raw HTML to Claude and get back cleaned HTML."""
    client = anthropic.Anthropic(api_key=api_key)

    # Truncate very large files to avoid token limits while keeping context
    max_chars = 180_000  # ~45k tokens input buffer
    if len(html_content) > max_chars:
        st.warning(
            f"⚠️ HTML is large ({len(html_content):,} chars). "
            f"Only the first {max_chars:,} chars are sent to the model."
        )
        html_content = html_content[:max_chars]

    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=16384,
        system=SYSTEM_PROMPT,
        messages=[
            {
                "role": "user",
                "content": (
                    "Please clean the following forwarded-email newsletter HTML "
                    "according to your instructions. Return only the cleaned HTML.\n\n"
                    + html_content
                ),
            }
        ],
    )
    return message.content[0].text.strip()


def strip_markdown_fences(text: str) -> str:
    """Remove accidental ```html … ``` wrappers the model sometimes emits."""
    text = re.sub(r"^```[a-zA-Z]*\n?", "", text.strip())
    text = re.sub(r"\n?```$", "", text.strip())
    return text.strip()


# ── UI layout ─────────────────────────────────────────────────────────────────
left_col, right_col = st.columns([1, 1], gap="large")

with left_col:
    # ── Step 1 – API key ──────────────────────────────────────────────────────
    st.markdown('<div class="step-label">Step 1 — Anthropic API Key</div>', unsafe_allow_html=True)
    api_key_input = st.text_input(
        "API Key",
        type="password",
        placeholder="sk-ant-…",
        label_visibility="collapsed",
        help="Your Anthropic API key. Never stored — only used for this session.",
    )

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Step 2 – HTML input ───────────────────────────────────────────────────
    st.markdown('<div class="step-label">Step 2 — Provide the Email HTML</div>', unsafe_allow_html=True)

    input_tab_upload, input_tab_paste = st.tabs(["📂 Upload file", "📋 Paste HTML"])

    raw_html: str = ""

    with input_tab_upload:
        uploaded_file = st.file_uploader(
            "Drop an .html file here",
            type=["html", "htm"],
            label_visibility="collapsed",
        )
        if uploaded_file:
            raw_html = uploaded_file.read().decode("utf-8", errors="replace")
            st.success(f"✅ Loaded **{uploaded_file.name}** ({len(raw_html):,} chars)")

    with input_tab_paste:
        pasted = st.text_area(
            "Paste HTML here",
            height=280,
            placeholder="<html>…</html>",
            label_visibility="collapsed",
        )
        if pasted.strip():
            raw_html = pasted.strip()

    # Show character / size info
    if raw_html:
        st.caption(f"Input size: {len(raw_html):,} characters")

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Step 3 – Process ─────────────────────────────────────────────────────
    st.markdown('<div class="step-label">Step 3 — Clean & Preview</div>', unsafe_allow_html=True)
    run_btn = st.button("🧹 Clean Newsletter HTML", use_container_width=True)

    # ── Session state ─────────────────────────────────────────────────────────
    if "cleaned_html" not in st.session_state:
        st.session_state.cleaned_html = None
    if "error_msg" not in st.session_state:
        st.session_state.error_msg = None

    if run_btn:
        if not api_key_input:
            st.error("Please enter your Anthropic API key.")
        elif not raw_html:
            st.error("Please upload or paste an HTML file first.")
        else:
            with st.spinner("Sending to Claude — this may take 20–60 seconds for large newsletters…"):
                try:
                    result = clean_html_with_claude(raw_html, api_key_input)
                    result = strip_markdown_fences(result)
                    st.session_state.cleaned_html = result
                    st.session_state.error_msg = None
                except anthropic.AuthenticationError:
                    st.session_state.error_msg = "❌ Invalid API key — please check and try again."
                    st.session_state.cleaned_html = None
                except anthropic.RateLimitError:
                    st.session_state.error_msg = "❌ Rate limit hit — please wait a moment and retry."
                    st.session_state.cleaned_html = None
                except Exception as exc:
                    st.session_state.error_msg = f"❌ Unexpected error: {exc}"
                    st.session_state.cleaned_html = None

    if st.session_state.error_msg:
        st.error(st.session_state.error_msg)

    # ── Download + print buttons (shown after success) ────────────────────────
    if st.session_state.cleaned_html:
        st.markdown(
            '<span class="badge-success">✔ Cleaned successfully</span>',
            unsafe_allow_html=True,
        )
        st.markdown("<br>", unsafe_allow_html=True)

        st.download_button(
            "⬇️  Download cleaned HTML",
            data=st.session_state.cleaned_html.encode("utf-8"),
            file_name="newsletter_cleaned.html",
            mime="text/html",
            use_container_width=True,
        )

        # Print / Save as PDF — build a standalone page, then open it via a
        # Blob URL (data: URIs are blocked by modern browsers for new-tab nav).
        import json
        import streamlit.components.v1 as components

        PRINT_PAGE = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <style>
    body {{ margin: 0; }}
    #printBtn {{
      position: fixed; top: 12px; right: 16px; z-index: 9999;
      background: #0f3460; color: white; border: none; border-radius: 8px;
      padding: 10px 22px; font-size: 15px; font-family: sans-serif;
      cursor: pointer; box-shadow: 0 4px 12px rgba(0,0,0,.25);
    }}
    #printBtn:hover {{ background: #16539e; }}
    @media print {{ #printBtn {{ display: none; }} }}
  </style>
</head>
<body>
  <button id="printBtn" onclick="window.print()">🖨 Print / Save as PDF</button>
  {st.session_state.cleaned_html}
</body>
</html>"""

        # json.dumps safely escapes all quotes, backslashes, and newlines so
        # the full HTML embeds cleanly as a JS string literal.
        escaped_html = json.dumps(PRINT_PAGE)

        components.html(
            f"""
            <script>
              function openPrintView() {{
                const htmlContent = {escaped_html};
                const blob = new Blob([htmlContent], {{ type: 'text/html' }});
                const url = URL.createObjectURL(blob);
                window.open(url, '_blank');
              }}
            </script>
            <button onclick="openPrintView()" style="
              width: 100%;
              padding: .6rem 1.6rem;
              border-radius: 9px;
              background: #e8f0fe;
              color: #0f3460;
              border: 1.5px solid #c5d5f5;
              font-size: .95rem;
              font-weight: 500;
              cursor: pointer;
              font-family: sans-serif;
              margin-top: .25rem;
            ">
              🖨️ Open Print / PDF View
            </button>
            """,
            height=60,
        )
        st.caption("Opens a new tab with a Print button. In the browser print dialog, choose 'Save as PDF'.")

        # Raw HTML expander
        with st.expander("🔍 View cleaned HTML source", expanded=False):
            st.code(st.session_state.cleaned_html, language="html", line_numbers=True)

# ── Right column: live preview ────────────────────────────────────────────────
with right_col:
    st.markdown('<div class="step-label">Preview</div>', unsafe_allow_html=True)

    if st.session_state.cleaned_html:
        # Wrap in a scrollable iframe via components.html
        import streamlit.components.v1 as components
        components.html(
            st.session_state.cleaned_html,
            height=820,
            scrolling=True,
        )
    else:
        st.markdown(
            """
            <div style="height:820px;display:flex;align-items:center;justify-content:center;
                        border:2px dashed #d1d9e6;border-radius:12px;color:#94a3b8;
                        font-size:1.1rem;flex-direction:column;gap:.6rem;">
              <span style="font-size:3rem;">📰</span>
              <span>Cleaned newsletter will appear here</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

# ── Footer ────────────────────────────────────────────────────────────────────
st.markdown("<br><br>", unsafe_allow_html=True)
st.markdown(
    """
    <hr style="border:none;border-top:1px solid #e2e8f0;margin-bottom:1rem;">
    <p style="color:#94a3b8;font-size:.8rem;text-align:center;">
      Powered by Claude claude-sonnet-4-6 · Your API key is never stored · HTML is processed in-memory only
    </p>
    """,
    unsafe_allow_html=True,
)
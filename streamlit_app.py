"""SQL Transpiler — side-by-side SQL dialect conversion powered by sqlglot."""

import re
import time

import sqlglot
import streamlit as st
from sqlglot import transpile

st.set_page_config(
    page_title="SQL Transpiler",
    page_icon="🔁",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# --------------------------------------------------------------------- constants

EXAMPLE_SQL = """\
-- Daily revenue by country, last 7 days
SELECT
    DATE_FORMAT(o.created_at, '%Y-%m-%d') AS order_day,
    c.country,
    COUNT(*) AS order_count,
    SUM(o.amount) AS revenue
FROM orders AS o
JOIN customers AS c ON c.id = o.customer_id
WHERE o.created_at >= DATE_SUB(NOW(), INTERVAL 7 DAY)
GROUP BY order_day, c.country
ORDER BY revenue DESC
LIMIT 10;
"""

DIALECT_LABELS = {
    "athena": "Athena",
    "bigquery": "BigQuery",
    "clickhouse": "ClickHouse",
    "databricks": "Databricks",
    "doris": "Doris",
    "drill": "Drill",
    "druid": "Druid",
    "duckdb": "DuckDB",
    "dune": "Dune",
    "exasol": "Exasol",
    "fabric": "Fabric",
    "hive": "Hive",
    "materialize": "Materialize",
    "mysql": "MySQL",
    "oracle": "Oracle",
    "postgres": "PostgreSQL",
    "presto": "Presto",
    "prql": "PRQL",
    "redshift": "Redshift",
    "risingwave": "RisingWave",
    "singlestore": "SingleStore",
    "snowflake": "Snowflake",
    "solr": "Solr",
    "spark": "Spark",
    "sqlite": "SQLite",
    "starrocks": "StarRocks",
    "tableau": "Tableau",
    "teradata": "Teradata",
    "trino": "Trino",
    "tsql": "T-SQL",
    "vertica": "Vertica",
}

DIALECTS = sorted(d.value for d in sqlglot.Dialects if d.value)
EDITOR_HEIGHT = 430


def dialect_label(value: str) -> str:
    return DIALECT_LABELS.get(value, value.replace("_", " ").title())


ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
TOKEN_REPR = re.compile(r"<Token token_type: TokenType\.\w+, text: (.*?), line:.*?>", re.DOTALL)


def clean_error(message: str) -> str:
    """Make sqlglot parse errors readable: drop ANSI codes and raw token reprs."""
    message = ANSI_ESCAPE.sub("", message)
    return TOKEN_REPR.sub(lambda m: f"'{m.group(1)}'", message)


# --------------------------------------------------------------------- callbacks


def swap_dialects() -> None:
    st.session_state.read_dialect, st.session_state.write_dialect = (
        st.session_state.write_dialect,
        st.session_state.read_dialect,
    )


def load_example() -> None:
    st.session_state.sql_input = EXAMPLE_SQL


def clear_input() -> None:
    st.session_state.sql_input = ""


# --------------------------------------------------------------------- styling

st.markdown(
    """
    <style>
    .stMainBlockContainer, .stMain .block-container {
        padding-top: 1.5rem;
        padding-bottom: 1rem;
        max-width: 1480px;
    }

    /* header */
    .app-header { display: flex; align-items: center; gap: .9rem; margin-bottom: 1.1rem; }
    .app-logo {
        width: 46px; height: 46px; border-radius: 13px; flex: none;
        display: flex; align-items: center; justify-content: center;
        background: linear-gradient(135deg, #ff4b4b 0%, #ff7a59 60%, #ff9e6b 100%);
        color: #fff; font-size: 1.45rem; font-weight: 700;
        box-shadow: 0 6px 16px rgba(255, 75, 75, .35);
    }
    .app-title { margin: 0; font-size: 1.5rem; font-weight: 750; letter-spacing: -.02em; line-height: 1.25; color: inherit; }
    .app-subtitle { margin: 0; font-size: .85rem; opacity: .65; }
    .app-subtitle a { color: inherit; font-weight: 600; text-decoration: none; border-bottom: 1px dotted currentColor; }

    /* toolbar */
    .st-key-swap_btn button {
        height: 2.5rem; min-height: 2.5rem; padding: 0;
        border-radius: 10px; font-size: 1.1rem;
    }

    /* editor panes */
    .pane-head {
        display: flex; align-items: center; gap: .45rem;
        font-size: .72rem; font-weight: 700; letter-spacing: .09em; text-transform: uppercase;
        opacity: .75; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .dot { width: 8px; height: 8px; border-radius: 50%; flex: none; }
    .dot-src { background: #ff4b4b; }
    .dot-out { background: #10b981; }

    .st-key-input_pane [data-testid="stTextAreaRootElement"] { background: transparent; border: none; box-shadow: none; }
    .st-key-input_pane [data-testid="stTextAreaRootElement"]:focus-within { box-shadow: 0 0 0 1px #ff4b4b; }
    .st-key-input_pane textarea {
        font-family: ui-monospace, "Cascadia Code", "JetBrains Mono", Consolas, monospace;
        font-size: .85rem; line-height: 1.6; tab-size: 4;
        border: none; box-shadow: none; background: transparent;
        padding: .25rem .1rem;
    }
    .st-key-input_pane [data-testid="InputInstructions"] { display: none; }

    .st-key-input_pane [data-testid="stButton"] button,
    .st-key-output_pane [data-testid="stDownloadButton"] button {
        height: 1.8rem; min-height: 1.8rem; padding: 0 .6rem;
        font-size: .72rem; font-weight: 600; border-radius: 8px; line-height: 1;
    }

    .badge-wrap { text-align: right; }
    .badge {
        display: inline-block; padding: .18rem .6rem; border-radius: 999px;
        font-size: .7rem; font-weight: 650; white-space: nowrap;
    }
    .badge-ok   { background: rgba(16, 185, 129, .12); color: #059669; }
    .badge-err  { background: rgba(239, 68, 68, .12);  color: #dc2626; }
    .badge-idle { background: rgba(100, 116, 139, .12); color: #64748b; }

    .empty-state { padding: 7.5rem 1rem; text-align: center; opacity: .55; }
    .empty-state .icon { font-size: 1.6rem; margin-bottom: .4rem; }
    .empty-state .hint { font-size: .8rem; line-height: 1.6; }

    .app-footer { text-align: center; font-size: .75rem; opacity: .5; margin-top: 1rem; }

    /* polish */
    [data-testid="stAppDeployButton"], [data-testid="stDeployButton"] { display: none; }

    @media (max-width: 1100px) {
        .st-key-toolbar [data-testid="stHorizontalBlock"] { flex-wrap: wrap; row-gap: .9rem; }
        .st-key-toolbar [data-testid="stColumn"] { min-width: 168px; }
        .st-key-toolbar [data-testid="stColumn"]:has(.st-key-swap_btn) { min-width: 44px; flex: 0 0 44px; }
    }
    .st-key-toolbar [data-testid="stCheckbox"] p { white-space: nowrap; }

    .st-key-output_scroll,
    .st-key-output_scroll > [data-testid="stVerticalBlock"] { border: none; padding: 0; }

    .st-key-input_pane [data-testid="stHorizontalBlock"],
    .st-key-output_pane [data-testid="stHorizontalBlock"] { flex-wrap: wrap; row-gap: .5rem; }
    .st-key-input_pane [data-testid="stColumn"]:has(.pane-head),
    .st-key-output_pane [data-testid="stColumn"]:has(.pane-head) { min-width: 120px; }
    .st-key-input_pane [data-testid="stColumn"]:has([data-testid="stButton"]),
    .st-key-output_pane [data-testid="stColumn"]:has([data-testid="stDownloadButton"]) { min-width: 64px; }
    .st-key-output_pane [data-testid="stColumn"]:has(.badge-wrap) { min-width: 120px; }
    @media (max-width: 1100px) {
        .st-key-input_pane [data-testid="stHorizontalBlock"] [data-testid="stColumn"],
        .st-key-output_pane [data-testid="stHorizontalBlock"] [data-testid="stColumn"] { width: auto !important; }
        .st-key-input_pane [data-testid="stColumn"]:has(.pane-head),
        .st-key-output_pane [data-testid="stColumn"]:has(.pane-head) { flex: 1 1 auto; }
        .st-key-input_pane [data-testid="stColumn"]:has([data-testid="stButton"]),
        .st-key-output_pane [data-testid="stColumn"]:has([data-testid="stDownloadButton"]) { flex: 0 0 auto; }
        .st-key-output_pane [data-testid="stColumn"]:has(.badge-wrap) { flex: 0 1 auto; min-width: 0; }
    }
    @media (max-width: 900px) {
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-input_pane) { flex-direction: column; }
        [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-input_pane) > [data-testid="stColumn"] { width: auto !important; }
    }
    .st-key-input_pane [data-testid="stButton"] button,
    .st-key-output_pane [data-testid="stDownloadButton"] button { white-space: nowrap; }

    .badge-wrap { overflow: hidden; }
    .badge { max-width: 100%; overflow: hidden; text-overflow: ellipsis; }

    .st-key-output_pane [data-testid="stCode"] pre {
        background: transparent; border: none;
        padding: .25rem .1rem;
        font-family: ui-monospace, "Cascadia Code", "JetBrains Mono", Consolas, monospace;
        font-size: .85rem; line-height: 1.6;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --------------------------------------------------------------------- state

if "sql_input" not in st.session_state:
    st.session_state.sql_input = EXAMPLE_SQL
if "read_dialect" not in st.session_state:
    st.session_state.read_dialect = "mysql"
if "write_dialect" not in st.session_state:
    st.session_state.write_dialect = "postgres"

# --------------------------------------------------------------------- header

st.markdown(
    f"""
    <div class="app-header">
      <div class="app-logo">⇄</div>
      <div>
        <h1 class="app-title">SQL Transpiler</h1>
        <p class="app-subtitle">Convert SQL between {len(DIALECTS)} dialects instantly · powered by
          <a href="https://github.com/tobymao/sqlglot" target="_blank">sqlglot</a></p>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# --------------------------------------------------------------------- toolbar

with st.container(border=True, key="toolbar"):
    c_read, c_swap, c_write, c_pretty, c_identify, c_indent = st.columns(
        [2.7, 0.55, 2.7, 1.55, 1.95, 1.25], vertical_alignment="bottom"
    )
    c_read.selectbox(
        "Source dialect",
        DIALECTS,
        format_func=dialect_label,
        key="read_dialect",
    )
    c_swap.button(
        "⇄",
        key="swap_btn",
        on_click=swap_dialects,
        help="Swap source and target dialects",
        use_container_width=True,
    )
    c_write.selectbox(
        "Target dialect",
        DIALECTS,
        format_func=dialect_label,
        key="write_dialect",
    )
    c_pretty.toggle(
        "Pretty print",
        value=True,
        key="pretty",
        help="Format the output with line breaks and indentation",
    )
    c_identify.toggle(
        "Quote identifiers",
        value=True,
        key="identify",
        help='Quote identifiers in the output, e.g. "column_name"',
    )
    c_indent.selectbox(
        "Indent",
        (2, 4, 8),
        index=1,
        format_func=lambda n: f"{n} spaces",
        key="indent",
    )

# --------------------------------------------------------------------- transpile

source_sql = st.session_state.sql_input
read_dialect = st.session_state.read_dialect
write_dialect = st.session_state.write_dialect

output_sql = ""
error = None
statements = 0
elapsed_ms = 0.0

if source_sql.strip():
    started = time.perf_counter()
    try:
        parts = [
            part
            for part in transpile(
                source_sql,
                read=read_dialect,
                write=write_dialect,
                pretty=st.session_state.pretty,
                identify=st.session_state.identify,
                pad=st.session_state.indent,
                indent=st.session_state.indent,
            )
            if part.strip()
        ]
        if parts:
            output_sql = ";\n\n".join(parts) + ";"
            statements = len(parts)
    except Exception as exc:  # noqa: BLE001 - surface any sqlglot error to the user
        error = clean_error(str(exc))
    elapsed_ms = (time.perf_counter() - started) * 1000

if error:
    badge = '<span class="badge badge-err">✕ Transpilation failed</span>'
elif output_sql:
    plural = "s" if statements != 1 else ""
    badge = (
        f'<span class="badge badge-ok">✓ {statements} statement{plural}'
        f" · {elapsed_ms:.1f} ms</span>"
    )
else:
    badge = '<span class="badge badge-idle">Waiting for input</span>'

# --------------------------------------------------------------------- editor panes

col_in, col_out = st.columns(2, gap="medium")

with col_in:
    with st.container(border=True, key="input_pane"):
        head_l, head_ex, head_cl = st.columns(
            [0.64, 0.18, 0.18], vertical_alignment="center"
        )
        head_l.markdown(
            f'<div class="pane-head"><span class="dot dot-src"></span>'
            f"Source · {dialect_label(read_dialect)}</div>",
            unsafe_allow_html=True,
        )
        head_ex.button(
            "Example",
            key="example_btn",
            on_click=load_example,
            use_container_width=True,
            help="Load a sample MySQL query",
        )
        head_cl.button(
            "Clear",
            key="clear_btn",
            on_click=clear_input,
            use_container_width=True,
            help="Clear the input",
        )
        st.text_area(
            "SQL input",
            key="sql_input",
            height=EDITOR_HEIGHT,
            label_visibility="collapsed",
            placeholder="Paste or type your SQL here…",
        )

with col_out:
    with st.container(border=True, key="output_pane"):
        head_t, head_b, head_d = st.columns(
            [0.5, 0.32, 0.18], vertical_alignment="center"
        )
        head_t.markdown(
            f'<div class="pane-head"><span class="dot dot-out"></span>'
            f"Target · {dialect_label(write_dialect)}</div>",
            unsafe_allow_html=True,
        )
        head_b.markdown(
            f'<div class="badge-wrap">{badge}</div>', unsafe_allow_html=True
        )
        head_d.download_button(
            "⬇ SQL",
            data=output_sql or "",
            file_name=f"transpiled_{write_dialect}.sql",
            mime="text/plain",
            disabled=not output_sql,
            use_container_width=True,
            help="Download the transpiled SQL",
        )
        with st.container(height=EDITOR_HEIGHT + 2, key="output_scroll"):
            if error:
                st.error(error, icon="🚨")
                st.caption(
                    "Tip: make sure the SQL is valid in the selected source dialect."
                )
            elif output_sql:
                st.code(output_sql, language="sql", line_numbers=True)
            else:
                st.markdown(
                    '<div class="empty-state"><div class="icon">✨</div>'
                    '<div class="hint">Type or paste SQL on the left —<br>'
                    "the result appears here instantly.</div></div>",
                    unsafe_allow_html=True,
                )

# --------------------------------------------------------------------- footer

st.markdown(
    f'<div class="app-footer">Results update automatically as you type'
    f" (Ctrl+Enter applies edits) · {len(DIALECTS)} dialects ·"
    f' sqlglot {sqlglot.__version__}</div>',
    unsafe_allow_html=True,
)

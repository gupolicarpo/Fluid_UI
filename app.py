from __future__ import annotations

import time
import streamlit as st

from fluid_engine import (
    apply_operations,
    build_confirmation_message,
    create_execution_plan,
    dataframe_to_xlsx_bytes,
    load_uploaded_table,
)

st.set_page_config(page_title="Fluid OS", layout="wide")
st.title("Fluid OS — AI Operated Workspace")
st.caption("Connect your OpenAI key once, then ask the AI to run tasks or generate a temporary dashboard.")

if "workspace_active" not in st.session_state:
    st.session_state.workspace_active = False
if "source_df" not in st.session_state:
    st.session_state.source_df = None
if "result_df" not in st.session_state:
    st.session_state.result_df = None
if "ops_log" not in st.session_state:
    st.session_state.ops_log = []
if "confirmation" not in st.session_state:
    st.session_state.confirmation = ""
if "last_plan" not in st.session_state:
    st.session_state.last_plan = None

with st.sidebar:
    st.subheader("AI Connection")
    api_key = st.text_input("OpenAI API Key", type="password", help="Optional. If empty, local heuristic mode is used.")
    model_name = st.text_input("Model", value="gpt-4o-mini")
    st.markdown("### Windows app")
    st.code("python desktop_app.py")
    st.caption("This opens Fluid OS in a desktop window on Windows 11.")

left, right = st.columns([2, 1])

with left:
    upload = st.file_uploader("Upload CSV/XLSX", type=["csv", "xlsx"])
    if upload is not None:
        try:
            df, parser_info = load_uploaded_table(upload)
            st.session_state.source_df = df
            st.success(f"Loaded {len(st.session_state.source_df)} rows from {upload.name} ({parser_info})")
        except Exception as exc:
            st.session_state.source_df = None
            st.error(f"Could not read file '{upload.name}'. {exc}")

    prompt = st.text_area(
        "What should the AI do?",
        placeholder="Ex: organize this table silently, or compare monthly revenue in a chart and let me decide.",
        height=90,
    )

    if st.button("Run with AI", type="primary", use_container_width=True):
        if st.session_state.source_df is None:
            st.error("Upload data first.")
        else:
            plan = create_execution_plan(prompt, api_key=api_key, model=model_name)
            st.session_state.last_plan = plan
            st.session_state.result_df, st.session_state.ops_log = apply_operations(st.session_state.source_df, plan.operations)
            st.session_state.confirmation = build_confirmation_message(
                plan.operations,
                st.session_state.ops_log,
                len(st.session_state.result_df),
            )
            st.session_state.workspace_active = plan.mode == "dashboard"

    if st.session_state.last_plan:
        st.info(
            f"Planner source: **{st.session_state.last_plan.source}** · mode: **{st.session_state.last_plan.mode}**\n\n"
            f"Reasoning: {st.session_state.last_plan.reasoning}"
        )

    if st.session_state.confirmation:
        st.success(st.session_state.confirmation)

    if st.session_state.workspace_active and st.session_state.result_df is not None:
        st.info("Temporary Executive Dashboard (generated just-in-time)")
        progress = st.progress(0, text="Preparing dashboard...")
        for i in range(1, 5):
            time.sleep(0.1)
            progress.progress(i * 25)
        st.session_state.result_df = st.data_editor(st.session_state.result_df, use_container_width=True, num_rows="dynamic")

        if st.session_state.ops_log:
            with st.expander("Execution Log", expanded=True):
                for item in st.session_state.ops_log:
                    st.write(f"- **{item.name}**: {item.detail}")

        c1, c2 = st.columns(2)
        with c1:
            st.download_button(
                "Export CSV",
                st.session_state.result_df.to_csv(index=False).encode("utf-8"),
                "fluid_result.csv",
                "text/csv",
                use_container_width=True,
            )
        with c2:
            st.download_button(
                "Export XLSX",
                dataframe_to_xlsx_bytes(st.session_state.result_df),
                "fluid_result.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )

        if st.button("Approve & Dissolve Dashboard", use_container_width=True):
            st.session_state.workspace_active = False
            st.success("Approved. Dashboard dissolved.")

with right:
    st.subheader("Interaction policy")
    st.markdown(
        """
- Chore tasks: **silent automation** + confirmation.
- Complex analysis: **temporary dashboard**.
- After approval: dashboard disappears.
        """
    )
    st.subheader("Supported operations")
    st.code("remove duplicates\ndrop empty rows\nnormalize date columns\nmonthly revenue summary")
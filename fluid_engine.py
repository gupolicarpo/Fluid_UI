from __future__ import annotations

import io
import json
from dataclasses import dataclass
from typing import List, Tuple

import pandas as pd


@dataclass
class OperationResult:
    name: str
    detail: str


@dataclass
class ExecutionPlan:
    mode: str
    operations: List[str]
    reasoning: str
    source: str


def parse_user_intent(prompt: str) -> List[str]:
    text = (prompt or "").lower()
    ops: List[str] = []

    if any(k in text for k in ["duplicate", "dedupe", "dedup", "duplicad"]):
        ops.append("remove_duplicates")
    if any(k in text for k in ["empty rows", "blank rows", "drop empty", "linhas vazias"]):
        ops.append("drop_empty_rows")
    if any(k in text for k in ["normalize date", "normalise date", "standardize date", "data", "padroniza data"]):
        ops.append("normalize_dates")
    if any(k in text for k in ["monthly revenue", "revenue by month", "month revenue", "receita por mes", "receita mensal"]):
        ops.append("monthly_revenue_summary")

    return ops


def classify_interaction_mode(prompt: str, operations: List[str]) -> str:
    text = (prompt or "").lower()
    dashboard_keywords = ["compare", "explore", "visual", "chart", "graph", "decide", "approval", "what if", "simula", "comparar"]
    if any(k in text for k in dashboard_keywords):
        return "dashboard"
    if operations:
        return "silent"
    return "dashboard"


def _plan_from_heuristics(prompt: str) -> ExecutionPlan:
    operations = parse_user_intent(prompt)
    mode = classify_interaction_mode(prompt, operations)
    return ExecutionPlan(mode=mode, operations=operations, reasoning="Local heuristic planner used.", source="heuristic")


def _extract_json_object(text: str) -> str | None:
    if not text:
        return None
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    return text[start : end + 1]


def parse_plan_response(text: str) -> ExecutionPlan | None:
    raw = _extract_json_object(text)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None

    mode = data.get("mode")
    operations = data.get("operations")
    reasoning = data.get("reasoning", "")
    if mode not in {"silent", "dashboard"}:
        return None
    if not isinstance(operations, list):
        return None
    operations = [op for op in operations if isinstance(op, str)]
    return ExecutionPlan(mode=mode, operations=operations, reasoning=str(reasoning), source="openai")


def create_execution_plan(prompt: str, api_key: str | None = None, model: str = "gpt-4o-mini") -> ExecutionPlan:
    if not api_key:
        return _plan_from_heuristics(prompt)

    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        response = client.responses.create(
            model=model,
            input=(
                "Return ONLY JSON with schema: "
                '{"mode":"silent|dashboard","operations":["remove_duplicates","drop_empty_rows","normalize_dates","monthly_revenue_summary"],"reasoning":"..."}. '
                f"User prompt: {prompt}"
            ),
            temperature=0,
        )
        plan = parse_plan_response(response.output_text)
        if plan:
            return plan
    except Exception:
        pass

    return _plan_from_heuristics(prompt)


def load_uploaded_table(uploaded_file) -> tuple[pd.DataFrame, str]:
    name = (uploaded_file.name or "").lower()

    if name.endswith(".xlsx"):
        uploaded_file.seek(0)
        return pd.read_excel(uploaded_file), "excel"

    raw = uploaded_file.getvalue()
    return _load_csv_bytes(raw)


def _load_csv_bytes(raw: bytes) -> tuple[pd.DataFrame, str]:
    encodings = ["utf-8", "utf-8-sig", "latin1"]
    attempts = [
        ("auto-delimiter", {"sep": None, "engine": "python"}, "auto"),
        ("semicolon", {"sep": ";", "engine": "python"}, "semicolon"),
        ("comma", {"sep": ",", "engine": "python"}, "comma"),
        ("comma-skip-bad-lines", {"sep": ",", "engine": "python", "on_bad_lines": "skip"}, "comma+skip"),
    ]

    last_error = None
    for encoding in encodings:
        text = raw.decode(encoding, errors="replace")
        for _label, kwargs, parser_name in attempts:
            try:
                df = pd.read_csv(io.StringIO(text), **kwargs)
                if len(df.columns) == 0:
                    continue
                if len(df.columns) == 1:
                    only = str(df.columns[0])
                    if "," in only or ";" in only or "\t" in only:
                        continue
                return df, f"csv:{parser_name}:{encoding}"
            except Exception as exc:
                last_error = exc

    raise ValueError("Unable to parse CSV file. Try saving as UTF-8 CSV with consistent delimiters or upload as XLSX.") from last_error


def _likely_date_columns(df: pd.DataFrame) -> List[str]:
    return [col for col in df.columns if any(tok in str(col).lower() for tok in ["date", "time", "day", "data"])]


def _likely_revenue_column(df: pd.DataFrame):
    for col in df.columns:
        if any(tok in str(col).lower() for tok in ["revenue", "amount", "sales", "price", "total", "receita", "valor"]):
            return col
    numeric_cols = df.select_dtypes(include="number").columns
    return numeric_cols[0] if len(numeric_cols) > 0 else None


def apply_operations(df: pd.DataFrame, operations: List[str]) -> Tuple[pd.DataFrame, List[OperationResult]]:
    out = df.copy()
    log: List[OperationResult] = []

    for op in operations:
        if op == "remove_duplicates":
            before = len(out)
            out = out.drop_duplicates()
            log.append(OperationResult(op, f"Removed {before - len(out)} duplicate row(s)."))

        elif op == "drop_empty_rows":
            before = len(out)
            out = out.dropna(how="all")
            log.append(OperationResult(op, f"Dropped {before - len(out)} fully empty row(s)."))

        elif op == "normalize_dates":
            date_cols = _likely_date_columns(out)
            if not date_cols:
                log.append(OperationResult(op, "No likely date columns found."))
                continue
            converted = 0
            for col in date_cols:
                parsed = pd.to_datetime(out[col], errors="coerce", format="mixed")
                converted += int(parsed.notna().sum())
                out[col] = parsed.dt.strftime("%Y-%m-%d")
            log.append(OperationResult(op, f"Normalized {converted} date value(s) in {len(date_cols)} column(s)."))

        elif op == "monthly_revenue_summary":
            rev_col = _likely_revenue_column(out)
            date_cols = _likely_date_columns(out)
            if rev_col is None or not date_cols:
                log.append(OperationResult(op, "Need one date-like and one numeric revenue-like column."))
                continue
            date_col = date_cols[0]
            parsed_dates = pd.to_datetime(out[date_col], errors="coerce", format="mixed")
            monthly = (
                pd.DataFrame({"month": parsed_dates.dt.to_period("M").astype(str), "revenue": pd.to_numeric(out[rev_col], errors="coerce")})
                .dropna()
                .groupby("month", as_index=False)["revenue"]
                .sum()
                .rename(columns={"revenue": f"{rev_col}_sum"})
            )
            out = monthly
            log.append(OperationResult(op, f"Created monthly summary ({len(out)} row(s))."))

    return out, log


def build_confirmation_message(operations: List[str], logs: List[OperationResult], row_count: int) -> str:
    if not operations:
        return "Done. I reviewed your request, but no mapped data operation was identified yet."
    done = ", ".join(operations)
    return f"Done. Executed: {done}. Final dataset has {row_count} row(s)."


def dataframe_to_xlsx_bytes(df: pd.DataFrame) -> bytes:
    bio = io.BytesIO()
    with pd.ExcelWriter(bio, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Result")
    bio.seek(0)
    return bio.getvalue()
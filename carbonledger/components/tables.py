"""Tableaux et exports tabulaires."""

from __future__ import annotations

from io import BytesIO

import pandas as pd
import streamlit as st
from openpyxl.styles import Alignment, Font, PatternFill

from carbonledger.config import currency_symbol


def show_table(
    df: pd.DataFrame,
    *,
    height: int | None = None,
    column_config: dict | None = None,
    hide_index: bool = True,
    key: str | None = None,
) -> None:
    if df is None or df.empty:
        st.caption("Aucune donnée à afficher.")
        return
    kwargs = {
        "width": "stretch",
        "hide_index": hide_index,
        "column_config": column_config or {},
        "key": key,
    }
    if height is not None:
        kwargs["height"] = height
    st.dataframe(df, **kwargs)


def money_config(columns: list[str], currency: str, decimals: int = 0) -> dict:
    fmt = f"%.{decimals}f"
    return {
        column: st.column_config.NumberColumn(column, format=fmt, help=f"Montant en {currency}")
        for column in columns
    }


def numeric_config(columns: list[str], decimals: int = 1) -> dict:
    return {column: st.column_config.NumberColumn(column, format=f"%.{decimals}f") for column in columns}


def money_label(label: str, currency: str) -> str:
    return f"{label} ({currency_symbol(currency)})"


def excel_bytes(sheets: dict[str, pd.DataFrame]) -> bytes:
    """Construit un classeur Excel multi-feuilles avec des en-têtes lisibles."""
    buffer = BytesIO()
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(fill_type="solid", fgColor="0B5D4F")
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            safe_name = _safe_sheet_name(name)
            frame.to_excel(writer, sheet_name=safe_name, index=False)
            worksheet = writer.sheets[safe_name]
            worksheet.freeze_panes = "A2"
            for column_cells in worksheet.columns:
                length = max(
                    (len(str(cell.value)) for cell in column_cells if cell.value is not None),
                    default=10,
                )
                worksheet.column_dimensions[column_cells[0].column_letter].width = min(max(12, length + 2), 48)
            for cell in worksheet[1]:
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = Alignment(vertical="center")
            worksheet.row_dimensions[1].height = 22
    return buffer.getvalue()


def _safe_sheet_name(name: str) -> str:
    cleaned = "".join("_" if character in '[]:*?/\\' else character for character in name)
    return (cleaned or "Feuille")[:31]


def download_excel(label: str, sheets: dict[str, pd.DataFrame], filename: str, key: str) -> None:
    if not sheets:
        return
    st.download_button(
        label,
        data=excel_bytes(sheets),
        file_name=filename,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=key,
        width="content",
    )

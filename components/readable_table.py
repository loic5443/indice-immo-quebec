"""Full-text financial tables that become labelled cards on small screens."""
from html import escape
import streamlit as st


def readable_table(rows):
    if not rows:
        return
    columns = list(rows[0])
    header = ''.join(f'<th scope="col">{escape(str(key))}</th>' for key in columns)
    body = ''.join('<tr>' + ''.join(
        f'<td data-label="{escape(str(key), quote=True)}">{escape(str(row.get(key, "")))}</td>'
        for key in columns) + '</tr>' for row in rows)
    st.html(f'<div class="cenlio-readable-table"><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>')

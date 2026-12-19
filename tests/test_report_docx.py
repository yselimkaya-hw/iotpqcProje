"""scripts/report_docx.py: numaraların düz metne çevrilmesi."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import report_docx  # noqa: E402

SAMPLE = r"""
\section{Giriş}\label{sec:giris}
\subsection{Alt}\label{sec:alt}
\begin{equation} a = b \label{eq:a} \end{equation}
\begin{table}\caption[K]{T}\label{tab:t}\end{table}
Bkz. Bölüm~\ref{sec:alt}, (\ref{eq:a}), Tablo~\ref{tab:t}, Ek~\ref{sec:ek}.
\appendices
\section{Ekler}\label{sec:ek}
"""


def test_numbers_and_refs():
    labels, marks = report_docx.number(SAMPLE)
    assert labels == {"sec:giris": "1", "sec:alt": "1.1", "eq:a": "1", "tab:t": "1", "sec:ek": "A"}
    out = report_docx.replace_refs(report_docx.convert_floats(SAMPLE, marks), labels)
    assert "Bölüm~1.1, (1), Tablo~1, Ek~A" in out
    assert r"\section{1 Giriş}" in out and r"\section*{Ek A: Ekler}" in out
    # Kısa alt yazı, tablo listesi için işaret olur (docx_filter.lua onu Word TC alanına çevirir)
    assert r"\caption{\href{docxlist:T}{Tablo 1. K}\textbf{Tablo 1.} T}" in out
    assert "(1)}" in out and r"\label" not in out          # denklem numarası formülün içinde



def test_short_caption_required():
    """Kısa alt yazısı olmayan tablo, liste boş kalmasın diye hata verir."""
    import pytest
    sample = r"\begin{table}\caption{T}\label{tab:t}\end{table}"
    _, marks = report_docx.number(sample)
    with pytest.raises(SystemExit):
        report_docx.convert_floats(sample, marks)

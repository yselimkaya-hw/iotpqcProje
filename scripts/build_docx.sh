#!/usr/bin/env bash
# LaTeX raporundan Word (report/rapor.docx) ve LibreOffice (report/rapor.odt) dosyası üretir. sudo gerekmez.
#
# Kullanım: scripts/build_docx.sh
#
# Adımlar:
#   1. Şekil PNG'leri: results/figures/paper/png/ (scripts/paper_figures.py üretir, 300 dpi).
#      Eksik olan varsa aynı şeklin PDF'i pdftoppm ile 300 dpi'da PNG'ye çevrilir (uyarı verilir).
#   2. Biçim şablonu: report/sablon.docx varsa o, yoksa scripts/docx_reference.py üretir.
#   3. scripts/report_docx.py: numaraları düz metne çevirir, tek bir .tex yazar.
#   4. pandoc (.venv içindeki pypandoc_binary): denklemler Word'ün düzenlenebilir formülleri (OMML) olur,
#      atıflar references.bib + IEEE stili (report/ieee.csl) ile --citeproc'tan, kaynakça sonda.
#      Şekil ve tablo listeleri Word alanı olarak docx_filter.lua'dan gelir (kısa alt yazılardan).
#   5. LibreOffice varsa (scripts/lo_export.py): içindekileri güncelleyip .odt'ye çevirir (formüller
#      LibreOffice Math nesnesi olur) ve kontrol için PDF yapar.
#   6. scripts/check_docx.py: şekil, formül, kaynakça ve kırık atıf kontrolü.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
BUILD="$ROOT/report/build"
PNG="$ROOT/results/figures/paper/png"
mkdir -p "$BUILD" "$PNG"

PANDOC="$("$PY" -c 'import pypandoc; print(pypandoc.get_pandoc_path())')"
echo "pandoc: $("$PANDOC" --version | head -1)"

# 1. Şekiller
for pdf in "$ROOT"/results/figures/paper/tr/*.pdf; do
    name="$(basename "$pdf" .pdf)"
    if [[ ! -f "$PNG/$name.png" ]]; then
        echo "UYARI: $name.png yok; PDF'ten 300 dpi'da çevriliyor (paper_figures.py ile yeniden üretilebilir)"
        pdftoppm -r 300 -png -singlefile "$pdf" "$PNG/$name"
    fi
done

# 2. Biçim şablonu
if [[ -f "$ROOT/report/sablon.docx" ]]; then
    REFERENCE="$ROOT/report/sablon.docx"
else
    REFERENCE="$BUILD/reference.docx"
    "$PY" "$ROOT/scripts/docx_reference.py" "$PANDOC" "$REFERENCE"
fi

# 3. Numaraları düz metne çevir
"$PY" "$ROOT/scripts/report_docx.py" "$BUILD/rapor_pandoc.tex"

# 4. Word
"$PANDOC" "$BUILD/rapor_pandoc.tex" -f latex -o "$ROOT/report/rapor.docx" \
    --citeproc --bibliography "$ROOT/report/references.bib" --csl "$ROOT/report/ieee.csl" \
    --lua-filter "$ROOT/scripts/docx_filter.lua" \
    --reference-doc "$REFERENCE" \
    --toc --toc-depth=2 \
    -M lang=tr-TR -M toc-title="İçindekiler" -M reference-section-title="Kaynakça" \
    -M abstract-title="Özet" -M date="$(date +%d.%m.%Y)"
echo "report/rapor.docx yazıldı"

# 5. ODT ve kontrol PDF'i
if command -v soffice >/dev/null && /usr/bin/python3 -c "import uno" 2>/dev/null; then
    # İçindekiler güncellenerek kaydedilir (soffice --convert-to içindekileri boş bırakır)
    /usr/bin/python3 "$ROOT/scripts/lo_export.py" "$ROOT/report/rapor.docx" "$ROOT/report/rapor.odt" \
        "$BUILD/rapor.pdf"
else
    echo "LibreOffice yok: .odt ve kontrol PDF'i atlandı"
fi

# 6. Kontrol
"$PY" "$ROOT/scripts/check_docx.py"

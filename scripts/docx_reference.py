#!/usr/bin/env python3
"""Word raporunun biçim şablonunu (reference doc) üretir (sudo gerekmez).

Kullanım: .venv/bin/python scripts/docx_reference.py PANDOC ÇIKTI.docx

Pandoc'un varsayılan şablonundan başlar ve yalnızca şunları değiştirir:
  - yazı tipi Times New Roman 12 pt (LibreOffice'te metrik olarak eşdeğer Liberation Serif kullanılır)
  - 1,5 satır aralığı
  - A4 sayfa, 2,5 cm kenar boşlukları
  - başlıklar siyah ve aynı yazı tipinde; stil adları Word'ün yerleşik "Heading 1/2/3" stilleridir
    (Türkçe Word bunları "Başlık 1/2/3" olarak gösterir)
  - Word açılışta alanları günceller (içindekiler dolsun diye)
  - tablo hücreleri için "Table Text" stili: 10 pt, tek satır aralığı (docx_filter.lua hücrelere verir)
Bölümün kendi şablonu report/sablon.docx olarak konursa build_docx.sh onu kullanır, bu script çalışmaz.
"""

import re
import subprocess
import sys
import zipfile
from pathlib import Path

FONT = "Times New Roman"
SIZE_HALF_PT = 24          # 12 pt (Word yarım punto ile yazar)
TABLE_HALF_PT = 20         # tablo hücreleri 10 pt
LINE_240THS = 360          # 1,5 satır: 240 = tek satır
MARGIN_TWIPS = 1418        # 2,5 cm (1 cm = 567 twip)
A4_TWIPS = (11906, 16838)


def restyle(styles: str) -> str:
    fonts = f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}" w:cs="{FONT}"/>'
    # Varsayılan yazı tipi, boyut ve satır aralığı (bütün stiller bunlardan türer)
    styles = re.sub(r"<w:rPrDefault>.*?</w:rPrDefault>",
                    f'<w:rPrDefault><w:rPr>{fonts}<w:sz w:val="{SIZE_HALF_PT}"/>'
                    f'<w:szCs w:val="{SIZE_HALF_PT}"/><w:lang w:val="tr-TR"/></w:rPr></w:rPrDefault>',
                    styles, flags=re.S)
    styles = re.sub(r"<w:pPrDefault>.*?</w:pPrDefault>",
                    f'<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="{LINE_240THS}" '
                    f'w:lineRule="auto"/></w:pPr></w:pPrDefault>', styles, flags=re.S)
    # Stillerin kendi yazı tipi (tema yazı tipleri), rengi ve satır aralığı: kaldırılır ki varsayılan geçerli olsun
    styles = re.sub(r"<w:rFonts [^>]*/>", fonts, styles)
    styles = re.sub(r'<w:color w:val="[0-9A-Fa-f]{6}"[^>]*/>', "", styles)
    styles = re.sub(r'(<w:spacing [^>]*?)\s+w:line="\d+"\s+w:lineRule="\w+"', r"\1", styles)
    # Tablo hücre metni: 10 pt, tek satır aralığı, paragraf boşluğu yok
    table_text = ('<w:style w:type="paragraph" w:customStyle="1" w:styleId="TableText">'
                  '<w:name w:val="Table Text"/><w:basedOn w:val="Normal"/><w:qFormat/>'
                  '<w:pPr><w:spacing w:before="20" w:after="20" w:line="240" w:lineRule="auto"/></w:pPr>'
                  f'<w:rPr><w:sz w:val="{TABLE_HALF_PT}"/><w:szCs w:val="{TABLE_HALF_PT}"/></w:rPr></w:style>')
    return styles.replace("</w:styles>", table_text + "</w:styles>")


def resize_page(document: str) -> str:
    left = right = top = bottom = MARGIN_TWIPS
    page = (f'<w:pgSz w:w="{A4_TWIPS[0]}" w:h="{A4_TWIPS[1]}"/>'
            f'<w:pgMar w:top="{top}" w:right="{right}" w:bottom="{bottom}" w:left="{left}" '
            f'w:header="709" w:footer="709" w:gutter="0"/>')
    document = re.sub(r"<w:pgSz [^>]*/>", "", document)
    document = re.sub(r"<w:pgMar [^>]*/>", "", document)
    if "<w:sectPr" not in document:
        raise SystemExit("varsayılan şablonda sectPr bulunamadı")
    return re.sub(r"(<w:sectPr[^>]*>)", r"\1" + page, document, count=1)


def update_fields_on_open(settings: str) -> str:
    """Word açılışta alanları (içindekiler) güncellesin; pandoc içindekileri boş bir alan olarak yazar."""
    if "w:updateFields" in settings:
        return settings
    return settings.replace("</w:settings>", '<w:updateFields w:val="true"/></w:settings>')


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    pandoc, out = sys.argv[1], Path(sys.argv[2])
    default = subprocess.run([pandoc, "--print-default-data-file", "reference.docx"],
                             check=True, capture_output=True).stdout
    tmp = out.with_suffix(".default.docx")
    tmp.write_bytes(default)
    with zipfile.ZipFile(tmp) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item)
            if item.filename == "word/styles.xml":
                data = restyle(data.decode()).encode()
            elif item.filename == "word/document.xml":
                data = resize_page(data.decode()).encode()
            elif item.filename == "word/settings.xml":
                data = update_fields_on_open(data.decode()).encode()
            dst.writestr(item, data)
    tmp.unlink()
    print(f"{out}: {FONT} {SIZE_HALF_PT // 2} pt, satır aralığı {LINE_240THS / 240:g}, kenar 2,5 cm, A4")


if __name__ == "__main__":
    main()

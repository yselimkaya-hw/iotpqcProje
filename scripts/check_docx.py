#!/usr/bin/env python3
"""Üretilen Word/ODT raporunu LaTeX kaynağıyla karşılaştırır (sudo gerekmez).

Kullanım: .venv/bin/python scripts/check_docx.py   (scripts/build_docx.sh sonunda çalışır)

Kontroller:
  - şekil sayısı: LaTeX'teki figure ortamları = docx'teki resimler = ODT'deki resimler
  - formül sayısı: LaTeX'teki ayrı satır denklemler = docx'teki ayrı satır formüller; satır içi de sayılır
    ODT'de formüllerin LibreOffice Math nesnesi olduğu (resim olmadığı) kontrol edilir
  - "Şekil n." ve "Tablo n." alt yazılarının hepsi sırayla var mı
  - kaynakça oluşmuş mu, girdi sayısı bib'deki kaynak sayısına eşit mi
  - kırık atıf: "??", pandoc'un bulamadığı atıf ("anahtar?") ya da çözülmemiş \\ref kalmış mı
  - sarı vurgulu işaret sayısı = LaTeX'teki [DOĞRULA] ve [KAYNAK] sayısı (+ kaynakçadakiler)
  - kontrol PDF'i varsa: sayfa sayısı, gömülü resim sayısı, içindekiler dolu mu
Bir kontrol başarısızsa çıkış kodu 1'dir.
"""

import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report"


def latex_source() -> str:
    text = (REPORT / "main.tex").read_text()
    text = re.sub(r"\\input\{([^}]+)\}", lambda m: (REPORT / f"{m.group(1)}.tex").read_text(), text)
    return re.sub(r"(?<!\\)%.*", "", text)


def plain(xml: str) -> str:
    """docx/odt XML'inden yalnızca metin (paragraflar satır satır)."""
    xml = re.sub(r">\s+<", "><", xml)                    # XML girintileri metin değildir
    xml = re.sub(r"<w:instrText[^>]*>.*?</w:instrText>", "", xml)   # alan kodları (TC, TOC) görünmez
    xml = re.sub(r"</w:p>|</text:p>|</text:h>", "\n", xml)
    return re.sub(r"<[^>]+>", "", xml)


def main() -> None:
    failures = []

    def check(name: str, ok: bool, detail: str) -> None:
        print(f"  [{'TAMAM' if ok else 'HATA '}] {name}: {detail}")
        if not ok:
            failures.append(name)

    tex = latex_source()
    body = tex.split("\\begin{document}", 1)[1]
    n_fig = len(re.findall(r"\\begin\{figure\*?\}", body))
    n_tab = len(re.findall(r"\\begin\{table\}", body))
    n_eq = len(re.findall(r"\\begin\{equation\}", body))
    n_display = n_eq + len(re.findall(r"\\\[(?!\d)", body))      # \[2pt] satır aralığı değil
    n_inline = len(re.findall(r"(?<!\\)\$", body)) // 2
    n_marks = len(re.findall(r"\\dogrula\b|\\dogrulanot\{|\\kaynak\{", body))
    bib = (REPORT / "references.bib").read_text()
    n_bib = len(re.findall(r"^@\w+\{", bib, re.M))
    n_bib_marks = bib.count("[DOĞRULA]")

    with zipfile.ZipFile(REPORT / "rapor.docx") as z:
        doc = z.read("word/document.xml").decode()
    text = plain(doc)
    print("rapor.docx")
    images = len(re.findall(r"<pic:pic\b", doc))
    check("şekiller", images == n_fig, f"LaTeX {n_fig}, docx {images}")
    display = len(re.findall(r"<m:oMathPara\b", doc))
    total = len(re.findall(r"<m:oMath\b", doc))
    check("ayrı satır formüller", display == n_display,
          f"LaTeX {n_display} ({n_eq} numaralı), docx {display}")
    check("satır içi formüller", total - display == n_inline, f"LaTeX {n_inline}, docx {total - display}")
    check("TeX'ten çevrilemeyen formül", "\\begin{" not in text and "\\label" not in text,
          "kalmadı" if "\\begin{" not in text else "metinde ham LaTeX var")
    for word, n in (("Şekil", n_fig), ("Tablo", n_tab)):
        found = [int(x) for x in re.findall(rf"^{word} (\d+)\.", text, re.M)]
        check(f"{word.lower()} alt yazıları", found == list(range(1, n + 1)), f"{found}")
    # Denklem numarası: ayrı satır formülün metni "(n)" ile biter
    formulas = ["".join(re.findall(r"<m:t[^>]*>([^<]*)</m:t>", f))
                for f in re.findall(r"<m:oMathPara\b.*?</m:oMathPara>", doc, re.S)]
    eq_numbers = [int(m.group(1)) for f in formulas if (m := re.search(r"\((\d+)\)\s*$", f))]
    check("denklem numaraları", sorted(eq_numbers) == list(range(1, n_eq + 1)), f"{len(eq_numbers)} numara")
    refs = len(re.findall(r'<w:pStyle w:val="Bibliography"\s*/>', doc))
    check("kaynakça", "Kaynakça" in text and refs == n_bib, f"{refs} girdi (bib: {n_bib})")
    # Kırık atıf: LaTeX'in "??"su, kalmış \ref/\cite, ya da pandoc'un bulamadığı anahtar ("anahtar?")
    keys = re.findall(r"^@\w+\{([^,]+),", bib, re.M)
    broken = re.findall(r"\?\?|\\ref\{|\\cite\{", text) + [k for k in keys if f"{k}?" in text]
    check("kırık atıf", not broken, "yok" if not broken else f"{broken[:5]}")
    cites = sorted({int(n) for group in re.findall(r"\[(\d+(?:\]?,? ?\[?\d+)*)\]", text)
                    for n in re.findall(r"\d+", group)})
    check("atıf numaraları", cites == list(range(1, n_bib + 1)), f"metinde [1]..[{max(cites)}]")
    marks = len(re.findall(r'<w:highlight w:val="yellow"\s*/>', doc))
    highlighted = re.findall(r'<w:highlight w:val="yellow"\s*/>.*?<w:t[^>]*>([^<]*)', doc)
    starts = sum(t.startswith("[") for t in highlighted)
    check("sarı vurgulu işaretler", starts >= n_marks + n_bib_marks,
          f"{starts} işaret başlangıcı ({marks} vurgulu parça); LaTeX {n_marks} + kaynakça {n_bib_marks}")
    check("içindekiler alanı", 'TOC \\o' in doc or "w:instrText" in doc and "TOC" in doc, "var")
    for kind, word, n in (("F", "şekil", n_fig), ("T", "tablo", n_tab)):
        entries = len(re.findall(rf'TC "[^<"]*" \\f {kind} ', doc))
        has_list = f"TOC \\h \\z \\f {kind} " in doc
        check(f"{word} listesi", has_list and entries == n, f"alan {'var' if has_list else 'yok'}, {entries} girdi")

    odt = REPORT / "rapor.odt"
    if odt.exists():
        print("rapor.odt")
        with zipfile.ZipFile(odt) as z:
            content = z.read("content.xml").decode()
            names = z.namelist()
        objects = [n for n in names if re.fullmatch(r"Object \d+/content\.xml", n)]
        maths = sum("<math" in zipfile.ZipFile(odt).read(n).decode() for n in objects)
        check("formüller Math nesnesi", maths == n_display + n_inline,
              f"{maths} Math nesnesi (beklenen {n_display + n_inline})")
        pictures = len(re.findall(r'<draw:image xlink:href="Pictures/', content))
        check("şekiller", pictures == n_fig, f"{pictures} resim")

    pdf = REPORT / "build" / "rapor.pdf"
    if pdf.exists() and shutil.which("pdfinfo"):
        print("build/rapor.pdf (LibreOffice)")
        info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
        pages = int(re.search(r"Pages:\s+(\d+)", info).group(1))
        check("sayfa sayısı", pages > 0, str(pages))
        listing = subprocess.run(["pdfimages", "-list", str(pdf)], capture_output=True, text=True).stdout
        pdf_images = sum(1 for line in listing.splitlines()[2:] if line.split()[2] == "image")
        check("PDF'teki resimler", pdf_images == n_fig, f"{pdf_images} (beklenen {n_fig})")
        first = subprocess.run(["pdftotext", "-l", "3", str(pdf), "-"], capture_output=True, text=True).stdout
        toc = first.split("İçindekiler", 1)[-1][:3000]
        filled = "İçindekiler" in first and bool(re.search(r"^1 Giriş.*\d+\s*$", toc, re.M))
        check("içindekiler dolu (PDF)", filled, "sayfa numaralı" if filled else "boş görünüyor")

    print("SONUÇ:", "hepsi tamam" if not failures else f"{len(failures)} hata: {', '.join(failures)}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()

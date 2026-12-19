#!/usr/bin/env python3
"""LaTeX raporunu pandoc'un Word'e çevirebileceği tek bir .tex dosyasına dönüştürür (sudo gerekmez).

Kullanım: .venv/bin/python scripts/report_docx.py ÇIKTI.tex
(Genelde doğrudan değil, scripts/build_docx.sh içinden çağrılır.)

Pandoc, LaTeX'teki numaralamayı Word'e tam taşıyamıyor: etiketli denklemleri çeviremiyor, şekil ve tablo
alt yazılarına numara koymuyor, IEEE'nin ek (appendix) numaralamasını bilmiyor. Bu yüzden numaralar burada,
dönüştürmeden önce düz metne çevrilir:
  - bölümler 1, 2, ...; alt bölümler 1.1, 1.2, ...; ekler A, B, ...
  - şekiller ve tablolar kendi sıralarıyla, alt yazının başına "Şekil n." / "Tablo n."
  - numaralı denklemler, sağına "(n)" eklenmiş numarasız denkleme
  - her \\ref{...} gösterdiği numaraya
Ayrıca formüllerdeki ondalık virgül (0{,}992) tek parça yazılır, şekil yolları PNG'lere çevrilir, tablo notları tablonun altına paragraf olarak alınır ve IEEE'ye
özgü komutlar (\\thanks, \\markboth, IEEEkeywords) sadeleştirilir.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report"
PNG_DIR = ROOT / "results" / "figures" / "paper" / "png"
WIDE_CM, NARROW_CM = 16, 9          # figure* ve tek sütunluk figure genişliği (A4, 2,5 cm kenar)
NBSP = "\u00a0"                     # bölünmez boşluk

# Numaralanan yapılar: bölüm başlıkları, şekil/tablo/denklem ortamları ve etiketler
TOKEN = re.compile(r"\\(?P<head>section|subsection)\{|\\(?P<appendix>appendices)\b"
                   r"|\\begin\{(?P<open>figure\*?|table|equation)\}|\\end\{(?P<close>figure\*?|table|equation)\}"
                   r"|\\label\{(?P<label>[^}]+)\}")


def expand_inputs(text: str) -> str:
    """\\input{sections/x} satırlarını dosyanın içeriğiyle değiştirir."""
    return re.sub(r"\\input\{([^}]+)\}", lambda m: (REPORT / f"{m.group(1)}.tex").read_text(), text)


def number(body: str) -> tuple[dict[str, str], list[tuple[int, str, str]]]:
    """Metni baştan sona tarar. Döndürür: etiket -> numara, ve (konum, tür, numara) listesi."""
    labels, marks = {}, []
    sec = sub = fig = tab = eq = 0
    appendix = False
    current = None          # etiketin ait olacağı en son numara
    env = []                # açık şekil/tablo/denklem ortamları: (tür, numara)
    for m in TOKEN.finditer(body):
        if m["appendix"]:
            appendix, sec = True, 0
        elif m["head"] == "section":
            sec, sub = sec + 1, 0
            current = chr(ord("A") + sec - 1) if appendix else str(sec)
            marks.append((m.end(), "section", current))
        elif m["head"] == "subsection":
            sub += 1
            current = f"{chr(ord('A') + sec - 1) if appendix else sec}.{sub}"
            marks.append((m.end(), "subsection", current))
        elif m["open"]:
            kind = m["open"].rstrip("*")
            if kind == "figure":
                fig += 1
                env.append((kind, str(fig)))
            elif kind == "table":
                tab += 1
                env.append((kind, str(tab)))
            else:
                eq += 1
                env.append((kind, str(eq)))
            marks.append((m.start(), kind, env[-1][1]))
        elif m["close"]:
            env.pop()
        elif m["label"]:
            labels[m["label"]] = env[-1][1] if env else current
    return labels, marks


def caption_prefix(block: str, word: str, num: str) -> str:
    """Alt yazının başına "Şekil n." koyar. Kısa alt yazı (\\caption[kısa]{uzun}) şekil/tablo listesine
    girecek metindir: \\href{docxlist:F}{...} işaretine çevrilir, docx_filter.lua bunu Word'ün görünmeyen
    TC alanına çevirir (F: şekil listesi, T: tablo listesi)."""
    m = re.search(r"\\caption\[([^\]]*)\]\{", block)
    if not m:
        raise SystemExit(f"{word} {num}: kısa alt yazı yok (\\caption[kısa]{{uzun}} biçiminde yazılmalı)")
    kind = "F" if word == "Şekil" else "T"
    entry = rf"\href{{docxlist:{kind}}}{{{word} {num}. {m.group(1)}}}"
    return block[:m.start()] + rf"\caption{{{entry}\textbf{{{word} {num}.}} " + block[m.end():]


def convert_floats(body: str, marks) -> str:
    """Şekil, tablo ve denklem ortamlarını numaralarıyla yeniden yazar (sondan başa, konumlar bozulmasın)."""
    for pos, kind, num in sorted(marks, reverse=True):
        if kind in ("section", "subsection"):
            # \section{Başlık} -> \section{3 Başlık}; ekte "Ek A: Başlık" ve numarasız
            if num.isalpha():
                start = body.rfind("\\section{", 0, pos)
                body = body[:start] + "\\section*{Ek " + num + ": " + body[pos:]
            else:
                body = body[:pos] + num + " " + body[pos:]
            continue
        star = body.startswith(f"\\begin{{{kind}*}}", pos)
        end_tag = f"\\end{{{kind}{'*' if star else ''}}}"
        end = body.index(end_tag, pos) + len(end_tag)
        block = body[pos:end]
        if kind == "equation":
            inner = block[len("\\begin{equation}"):-len(end_tag)]
            inner = re.sub(r"\\label\{[^}]+\}", "", inner).strip()
            # Numara, formülün sonunda bölünmez boşluklarla (NBSP) ayrılır: LibreOffice Word
            # formüllerini içe alırken \\qquad dahil bütün boşlukları siler, NBSP'yi korur.
            block = f"\\[\n{inner} \\text{{{NBSP * 8}({num})}}\n\\]"
        elif kind == "figure":
            width = WIDE_CM if star else NARROW_CM

            def png(m):
                path = PNG_DIR / f"{m.group(1)}.png"
                if not path.exists():
                    raise SystemExit(f"PNG yok: {path} (önce scripts/build_docx.sh şekilleri üretmeli)")
                return f"\\includegraphics[width={width}cm]{{{path}}}"
            block = re.sub(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", png, block)
            block = caption_prefix(block, "Şekil", num).replace("\\begin{figure*}", "\\begin{figure}") \
                                                       .replace("\\end{figure*}", "\\end{figure}")
        else:
            block = caption_prefix(block, "Tablo", num)
            # Tablo altı not: "\\[2pt]\footnotesize\raggedright ..." -> tablonun altında ayrı paragraf
            note = re.search(r"\\end\{tabular\}\s*\\\\\[2pt\]\\footnotesize\\raggedright(.*?)\\end\{table\}",
                             block, re.S)
            if note:
                block = (block[:note.start()] + "\\end{tabular}\n\\end{table}\n\n"
                         + "\\textit{Not:} " + note.group(1).strip() + "\n")
        body = body[:pos] + block + body[end:]
    return body


def replace_refs(body: str, labels: dict[str, str]) -> str:
    missing = sorted(set(re.findall(r"\\ref\{([^}]+)\}", body)) - set(labels))
    if missing:
        raise SystemExit(f"Tanımsız etiket: {', '.join(missing)}")
    body = re.sub(r"\\ref\{([^}]+)\}", lambda m: labels[m.group(1)], body)
    return re.sub(r"\\label\{[^}]+\}", "", body)


def simplify_ieee(preamble: str, body: str) -> str:
    """IEEE'ye özgü komutları pandoc'un anladığı biçime çevirir."""
    title = re.search(r"\\title\{(.*?)\}\s*\n\s*\n", body, re.S).group(1).replace("\\\\", " ")
    body = re.sub(r"\\title\{.*?\}\s*\n\s*\n", "", body, count=1, flags=re.S)
    body = re.sub(r"\\author\{(.*?)%?\s*\\thanks\{.*?\}\}", r"\\author{\1}", body, flags=re.S)
    body = re.sub(r"\\markboth\{.*?\}\{.*?\}", "", body)
    body = body.replace("\\maketitle", "")
    # Anahtar kelimeler özetin son paragrafı olur (pandoc özeti içindekilerden önce yazar)
    keywords = re.search(r"\\begin\{IEEEkeywords\}(.*?)\\end\{IEEEkeywords\}", body, re.S)
    body = body.replace(keywords.group(0), "")
    body = body.replace("\\end{abstract}",
                        f"\n\\textbf{{Anahtar kelimeler:}} {keywords.group(1).strip()}\n\\end{{abstract}}", 1)
    # İngilizce özet, Türkçe özetin altına "Abstract" başlığıyla taşınır (pandoc tek bir özet tanır).
    # Başlık paragrafını docx_filter.lua özet başlığı biçimine çevirir.
    english = re.search(r"\\begin\{englishabstract\}(.*?)\\end\{englishabstract\}", body, re.S)
    body = body.replace(english.group(0), "")
    body = body.replace("\\end{abstract}",
                        f"\n\\textbf{{Abstract}}\n\n{english.group(1).strip()}\n\\end{{abstract}}", 1)
    # Şekil ve tablo listeleri: docx_filter.lua bu işaretleri başlık + Word TOC alanına çevirir
    body = body.replace("\\listoffigures", "\n\\href{docxlist:LOF}{Şekiller Listesi}\n")
    body = body.replace("\\listoftables", "\n\\href{docxlist:LOT}{Tablolar Listesi}\n")
    body = re.sub(r"\\appendices\b", "", body)
    # Kaynakçayı pandoc --citeproc üretir (yeri: metadata'daki reference-section-title)
    body = re.sub(r"\\bibliographystyle\{[^}]*\}|\\bibliography\{[^}]*\}", "", body)
    macros = "\n".join(re.findall(r"^\\newcommand.*$", preamble, re.M))
    return (f"\\documentclass{{article}}\n{macros}\n\\title{{{title}}}\n"
            f"\\begin{{document}}\n{body}")


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    text = (REPORT / "main.tex").read_text()
    preamble, body = text.split("\\begin{document}", 1)
    body = expand_inputs(body)
    body = re.sub(r"(?<!\\)%.*", "", body)        # LaTeX yorumları (\% hariç)
    # Formüllerde ondalık virgül 0{,}992 tek parça olsun: Word/LibreOffice virgülü ayraç sayıp boşluk koyar
    body = re.sub(r"(\d+)\{,\}(\d+)", r"\\text{\1,\2}", body)
    labels, marks = number(body)
    body = replace_refs(convert_floats(body, marks), labels)
    Path(sys.argv[1]).write_text(simplify_ieee(preamble, body))
    print(f"{sys.argv[1]}: {sum(k == 'figure' for _, k, _ in marks)} şekil, "
          f"{sum(k == 'table' for _, k, _ in marks)} tablo, "
          f"{sum(k == 'equation' for _, k, _ in marks)} numaralı denklem, {len(labels)} etiket")


if __name__ == "__main__":
    main()

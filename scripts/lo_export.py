#!/usr/bin/env python3
"""Word raporunu LibreOffice ile açar, içindekileri günceller, ODT ve PDF olarak kaydeder (sudo gerekmez).

Kullanım: /usr/bin/python3 scripts/lo_export.py GİRDİ.docx ÇIKTI.odt ÇIKTI.pdf
Sistem Python'u ile çalışır: LibreOffice'in "uno" modülü .venv'de yok.

Neden: "soffice --convert-to" içindekiler alanını güncellemeden kaydeder, içindekiler boş kalır.
Burada belge açılır, bütün dizinler (içindekiler) iki kez güncellenir (ilk güncelleme sayfa
numaralarını kaydırabilir), sonra kaydedilir. Word'ün formülleri ODT'de LibreOffice Math nesnesi olur.

Şekil ve tablo listeleri Word'de TC/TOC alanlarıdır (scripts/docx_filter.lua); LibreOffice bunları liste
olarak içe almadığı için add_caption_lists aynı listeleri LibreOffice dizini olarak kurar.
"""

import subprocess
import sys
import time
from pathlib import Path

import uno
from com.sun.star.beans import PropertyValue

PIPE = "iotpqc_rapor"


def prop(name, value):
    p = PropertyValue()
    p.Name, p.Value = name, value
    return p


def connect(profile: Path):
    """Ayrı profille, görünmez bir LibreOffice başlatır ve ona bağlanır."""
    office = subprocess.Popen(["soffice", f"-env:UserInstallation={profile.as_uri()}", "--headless",
                               "--invisible", "--norestore", f"--accept=pipe,name={PIPE};urp;"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    resolver = uno.getComponentContext().ServiceManager.createInstanceWithContext(
        "com.sun.star.bridge.UnoUrlResolver", uno.getComponentContext())
    for _ in range(60):
        try:
            ctx = resolver.resolve(f"uno:pipe,name={PIPE};urp;StarOffice.ComponentContext")
            return office, ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
        except Exception:
            time.sleep(0.5)
    office.terminate()
    raise SystemExit("LibreOffice'e bağlanılamadı")


# Liste başlığı -> (kullanıcı dizininin adı, listeye girecek alt yazıların başı)
CAPTION_LISTS = {"Şekiller Listesi": ("Şekiller", "Şekil "), "Tablolar Listesi": ("Tablolar", "Tablo ")}


def add_caption_lists(doc) -> None:
    """Şekil ve tablo listelerini LibreOffice dizini olarak kurar.

    docx_filter.lua her alt yazıya, kısa alt yazıyı taşıyan bir Word TC alanı koyar. LibreOffice bunları
    içindekiler işareti (ContentIndexMark) olarak alır ama hangi listeye ait olduklarını (\\f F / \\f T)
    tutmaz; liste alanlarını da boş bırakır. Bu yüzden her işaret, metnin başına göre ("Şekil " ya da
    "Tablo ") "Şekiller" ya da "Tablolar" adlı kullanıcı dizininin işaretine çevrilir ve liste başlığının
    altındaki boş paragrafa o kullanıcı dizini eklenir.
    """
    text = doc.getText()
    titles, marks = {}, []
    paragraphs = text.createEnumeration()
    while paragraphs.hasMoreElements():
        par = paragraphs.nextElement()
        if not par.supportsService("com.sun.star.text.Paragraph"):
            continue                                   # tablolar: alt yazılar tablonun dışında
        if par.getString() in CAPTION_LISTS:
            titles[par.getString()] = par
        portions = par.createEnumeration()
        while portions.hasMoreElements():
            portion = portions.nextElement()
            if portion.TextPortionType == "DocumentIndexMark" and portion.IsStart is not False:
                marks.append((par, portion.DocumentIndexMark))
    if len(titles) != len(CAPTION_LISTS):
        raise SystemExit(f"Liste başlıkları bulunamadı: {sorted(CAPTION_LISTS)}")
    counts = dict.fromkeys(CAPTION_LISTS, 0)
    for par, old in marks:
        entry = old.AlternativeText or old.getAnchor().getString()
        title = next((k for k, (_, prefix) in CAPTION_LISTS.items() if entry.startswith(prefix)), None)
        if title is None:
            continue
        mark = doc.createInstance("com.sun.star.text.UserIndexMark")
        mark.UserIndexName = CAPTION_LISTS[title][0]
        mark.AlternativeText = entry
        mark.Level = 1
        text.removeTextContent(old)
        text.insertTextContent(par.getStart(), mark, False)
        counts[title] += 1
    for title, par in titles.items():
        index = doc.createInstance("com.sun.star.text.UserIndex")
        index.UserIndexName = CAPTION_LISTS[title][0]
        index.Title = ""                               # başlık pandoc'un paragrafında zaten var
        index.CreateFromMarks = True
        cursor = text.createTextCursorByRange(par.getEnd())
        cursor.gotoNextParagraph(False)                # başlığın altındaki boş paragraf
        text.insertTextContent(cursor, index, False)
    print("liste girdileri: " + ", ".join(f"{k} {v}" for k, v in counts.items()))


TABLE_MATH_PT = 10     # tablo hücrelerinin yazı boyutu (scripts/docx_reference.py: Table Text)


def shrink_table_math(doc) -> int:
    """Tablo hücrelerindeki formülleri hücre metniyle aynı boyuta (10 pt) indirir.

    Word, formülü bulunduğu paragrafın boyutunda yazar; LibreOffice ise Word formülünü içe alırken
    Math nesnesine kendi varsayılanını (12 pt) verir. Tablolarda bu, formüllü hücreleri büyütüp
    sütunlara sığmamalarına yol açıyordu.
    """
    objects = doc.getEmbeddedObjects()
    changed = 0
    for name in objects.getElementNames():
        obj = objects.getByName(name)
        try:
            in_table = obj.getAnchor().TextTable is not None
        except Exception:
            in_table = False
        model = obj.Model                       # formülün kendisi (EmbeddedObject değil)
        if in_table and model is not None and model.supportsService("com.sun.star.formula.FormulaProperties"):
            model.BaseFontHeight = TABLE_MATH_PT
            obj.ExtendedControlOverEmbeddedObject.update()   # nesnenin boyutu ve görüntüsü yenilensin
            changed += 1
    return changed


def main() -> None:
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    docx, odt, pdf = (Path(a).resolve() for a in sys.argv[1:])
    office, desktop = connect(pdf.parent / "lo-profile")
    try:
        doc = desktop.loadComponentFromURL(docx.as_uri(), "_blank", 0, (prop("Hidden", True),))
        add_caption_lists(doc)
        print(f"tablolarda {shrink_table_math(doc)} formül {TABLE_MATH_PT} pt yapıldı")
        doc.reformat()                 # satır yükseklikleri küçülen formüllere göre yeniden hesaplansın
        indexes = doc.getDocumentIndexes()
        for _ in range(2):
            for i in range(indexes.getCount()):
                indexes.getByIndex(i).update()
        doc.storeToURL(odt.as_uri(), (prop("FilterName", "writer8"),))
        doc.storeToURL(pdf.as_uri(), (prop("FilterName", "writer_pdf_Export"),))
        print(f"{odt.name} ve {pdf.name} yazıldı ({indexes.getCount()} dizin güncellendi)")
        doc.close(True)
    finally:
        try:
            desktop.terminate()
        except Exception:
            pass                       # terminate bağlantıyı kopardığında istisna atabilir
        office.wait(timeout=60)


if __name__ == "__main__":
    main()

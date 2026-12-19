#!/usr/bin/env python3
"""Word raporunu LibreOffice ile açar, içindekileri günceller, ODT ve PDF olarak kaydeder (sudo gerekmez).

Kullanım: /usr/bin/python3 scripts/lo_export.py GİRDİ.docx ÇIKTI.odt ÇIKTI.pdf
Sistem Python'u ile çalışır: LibreOffice'in "uno" modülü .venv'de yok.

Neden: "soffice --convert-to" içindekiler alanını güncellemeden kaydeder, içindekiler boş kalır.
Burada belge açılır, bütün dizinler (içindekiler) iki kez güncellenir (ilk güncelleme sayfa
numaralarını kaydırabilir), sonra kaydedilir. Word'ün formülleri ODT'de LibreOffice Math nesnesi olur.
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


def main() -> None:
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    docx, odt, pdf = (Path(a).resolve() for a in sys.argv[1:])
    office, desktop = connect(pdf.parent / "lo-profile")
    try:
        doc = desktop.loadComponentFromURL(docx.as_uri(), "_blank", 0, (prop("Hidden", True),))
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

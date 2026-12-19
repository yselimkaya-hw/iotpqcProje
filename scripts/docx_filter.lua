-- Pandoc Lua filtresi (scripts/build_docx.sh kullanır).
-- LaTeX'te renkli yazılan taslak işaretleri ([DOĞRULA] kırmızı, [KAYNAK: ...] mavi) pandoc'ta
-- style="color: ..." taşıyan Span olur. Word'de sarı vurguyla görünsünler diye bu Span'lere "mark"
-- sınıfı eklenir; pandoc "mark" sınıfını Word'ün sarı highlight'ına çevirir. Kaynakçadaki işaretler de
-- (references.bib'de \textcolor{red}{[DOĞRULA]}) aynı yoldan geçer; bu yüzden filtre --citeproc'tan
-- sonra çalıştırılır.

function Span(el)
  local style = el.attributes["style"] or ""
  if style:match("color:%s*red") or style:match("color:%s*blue") then
    el.attributes["style"] = nil
    el.classes:insert("mark")
    return el
  end
end

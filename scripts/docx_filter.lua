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

-- İngilizce özetin başlığı: scripts/report_docx.py onu Türkçe özetin içine tek başına kalın bir
-- "Abstract" paragrafı olarak koyar. Bu paragraf, Türkçe "Özet" başlığıyla aynı biçimi ("Abstract Title")
-- alsın diye o paragraf stiline çevrilir (aşağıdaki Para işlevi).

-- Şekil ve tablo listeleri (scripts/report_docx.py'nin işaretleri):
--   \href{docxlist:F}{Şekil n. kısa alt yazı}  -> alt yazının içinde görünmeyen bir Word TC alanı
--   \href{docxlist:LOF}{Şekiller Listesi}      -> başlık + o TC alanlarını toplayan TOC alanı
-- Word, açılışta alanları güncelleyince listeler sayfa numaralarıyla dolar (pandoc --toc ile
-- settings.xml'e updateFields yazar). LibreOffice için scripts/lo_export.py aynı listeyi kurar.
-- pandoc'un --lof/--lot seçeneği alt yazının tamamını aldığı (formüller düşerek) için kullanılmadı.

local function xml_escape(s)
  return (s:gsub("&", "&amp;"):gsub("<", "&lt;"):gsub(">", "&gt;"))
end

local function field(instr)
  return '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
      .. '<w:r><w:instrText xml:space="preserve"> ' .. xml_escape(instr) .. ' </w:instrText></w:r>'
      .. '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
      .. '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
end

function Link(el)
  local kind = el.target:match("^docxlist:([FT])$")
  if kind then
    local text = pandoc.utils.stringify(el.content):gsub('"', "'")
    return pandoc.RawInline("openxml", field('TC "' .. text .. '" \\f ' .. kind .. ' \\l 1'))
  end
end

function Para(el)
  -- İngilizce özetin başlığı (yukarıdaki açıklama)
  if #el.content == 1 and el.content[1].t == "Strong"
     and pandoc.utils.stringify(el.content[1]) == "Abstract" then
    return pandoc.Div({pandoc.Para({pandoc.Str("Abstract")})}, {["custom-style"] = "Abstract Title"})
  end
  -- Liste yeri: başlık paragrafı + TOC alanı
  if #el.content == 1 and el.content[1].t == "Link" then
    local which = el.content[1].target:match("^docxlist:(LO[FT])$")
    if which then
      local title = xml_escape(pandoc.utils.stringify(el.content[1].content))
      local id = which == "LOF" and "F" or "T"
      return pandoc.RawBlock("openxml",
        '<w:p><w:pPr><w:pStyle w:val="TOCHeading"/></w:pPr><w:r><w:t>' .. title .. '</w:t></w:r></w:p>'
        .. '<w:p>' .. field('TOC \\h \\z \\f ' .. id .. ' \\l "1-1"') .. '</w:p>')
    end
  end
end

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

-- Tablo sütun genişlikleri. LaTeX'teki sütun tanımları iki sütunlu IEEE düzeni içindir; pandoc l/r/c
-- sütunlarına genişlik vermez (Word'de eşit bölünür) ve \columnwidth'i anlamaz. Burada her tablonun
-- genişliği içeriğinden hesaplanır (hizalama ve birleşik hücreler aynen kalır):
--   1. Her sütun için: en uzun gövde hücresi (tek satıra sığması için gereken uzunluk), en uzun kelime
--      (sütun bundan dar olursa kelime ortadan bölünür) ve başlık (en çok iki satıra sığsın).
--   2. Hepsi tek satıra sığıyorsa sütunlar bu uzunlukları (en çok %15 payla) alır; tablo dar kalabilir.
--   3. Sığmıyorsa kısa sütunlar (genelde sayılar) tek satırlık genişliklerini alır, kalan yeri uzun metin
--      sütunları eşit paylaşır (su doldurma). Hiçbir sütun en uzun kelimesinden dar olmaz.
-- Ölçüler yaklaşık: 10 pt Times'ta karakter başına 5,4 pt, hücre başına 14 pt (kenar boşluğu ve pay), metin genişliği
-- 16 cm. Hücreler "Table Text" stilini alır (10 pt, tek satır aralığı; scripts/docx_reference.py).

local TEXT_PT = 453.5      -- 16 cm
local CHAR_PT = 5.4
local PAD_PT = 14.0

-- Bir hücrenin görünen metin uzunluğu ve en uzun kelimesi (formüllerde TeX komutları sayılmaz)
local function visible_text(blocks)
  local parts = {}
  pandoc.walk_block(pandoc.Div(blocks), {
    Str = function(s) table.insert(parts, s.text) end,
    Space = function() table.insert(parts, " ") end,
    SoftBreak = function() table.insert(parts, " ") end,
    Math = function(m)
      -- TeX komutu bir karakter sayılır; işlem işaretlerinin (=, ±, ×, <, ...) iki yanındaki boşluklar eklenir
      local t = m.text:gsub("{,}", ",")
      t = t:gsub("\\(%a+)", function(cmd)
        if cmd == "pm" or cmd == "times" or cmd == "approx" or cmd == "le" or cmd == "ge" then return " x " end
        return "x"
      end)
      t = t:gsub("([=<>+])", " %1 "):gsub("[{}%^_~\\]", "")
      table.insert(parts, t)
    end,
  })
  return table.concat(parts)
end

-- Genişlik, "ortalama karakter" biriminde: büyük harfler (W, M, A, ...) küçük harflerden belirgin
-- biçimde geniş olduğu için 1,35 karakter sayılır.
local UPPER_TR = {["Ç"] = true, ["Ğ"] = true, ["İ"] = true, ["Ö"] = true, ["Ş"] = true, ["Ü"] = true}
local function text_width(s)
  local w = 0
  for _, code in utf8.codes(s) do
    local ch = utf8.char(code)
    if ch:match("^%u$") or UPPER_TR[ch] then w = w + 1.35 else w = w + 1 end
  end
  return w
end

local function measure(blocks)
  local text = visible_text(blocks)
  local longest = 0
  for word in text:gmatch("%S+") do longest = math.max(longest, text_width(word)) end
  return text_width(text), longest
end

local function each_cell(rows, fn)
  for _, row in ipairs(rows) do
    local col = 1
    for _, cell in ipairs(row.cells) do
      fn(col, cell)
      col = col + cell.col_span
    end
  end
end

local function caption_text(tbl)
  local text = pandoc.utils.stringify(tbl.caption.long or {})
  return text:sub(1, 60)
end

function Table(tbl)
  local n = #tbl.colspecs
  local body, word, head = {}, {}, {}
  for i = 1, n do body[i], word[i], head[i] = 0, 0, 0 end
  local function body_cell(col, cell)
    if cell.col_span == 1 then
      local len, longest = measure(cell.contents)
      body[col] = math.max(body[col], len)
      word[col] = math.max(word[col], longest)
    end
  end
  local function head_cell(col, cell)
    if cell.col_span == 1 then
      local len, longest = measure(cell.contents)
      head[col] = math.max(head[col], math.ceil(len / 2))
      word[col] = math.max(word[col], longest)
    end
  end
  each_cell(tbl.head.rows, head_cell)
  for _, b in ipairs(tbl.bodies) do
    each_cell(b.head, head_cell)
    each_cell(b.body, body_cell)
  end
  each_cell(tbl.foot.rows, body_cell)

  local need, min, total = {}, {}, 0
  for i = 1, n do
    need[i] = math.max(body[i], head[i], word[i], 1) * CHAR_PT + PAD_PT
    min[i] = math.max(word[i], 1) * CHAR_PT + PAD_PT
    total = total + need[i]
  end
  local width = {}
  if total <= TEXT_PT then
    -- sığıyor: artan yerden her sütuna en çok %15 pay (tablo yine de dar kalabilir)
    local scale = math.min(TEXT_PT / total, 1.15)
    for i = 1, n do width[i] = need[i] * scale end
  else
    -- su doldurma: payın altında kalan sütunlar tek satırlık genişliğini alır
    local flexible, rest = {}, TEXT_PT
    for i = 1, n do flexible[i] = true end
    local changed = true
    while changed do
      changed = false
      local count = 0
      for _ in pairs(flexible) do count = count + 1 end
      if count == 0 then break end
      local share = rest / count
      for i in pairs(flexible) do
        if need[i] <= share then
          width[i], rest, flexible[i], changed = need[i], rest - need[i], nil, true
        end
      end
    end
    -- kalan uzun sütunlar: önce en uzun kelimeleri kadar, artan yer bunlara eşit bölünür
    local count, mins = 0, 0
    for i in pairs(flexible) do count, mins = count + 1, mins + min[i] end
    for i in pairs(flexible) do width[i] = min[i] + math.max(rest - mins, 0) / count end
    local wrapped = {}
    for i in pairs(flexible) do
      table.insert(wrapped, string.format("sütun %d (%d/%d karakter)", i,
        math.floor((width[i] - PAD_PT) / CHAR_PT), math.ceil(math.max(body[i], head[i]))))
    end
    table.sort(wrapped)
    if rest < mins then
      io.stderr:write("UYARI: tablo sığmıyor: " .. caption_text(tbl) .. "\n")
    end
    io.stderr:write("tablo: " .. caption_text(tbl) .. " | kırılan: " .. table.concat(wrapped, ", ") .. "\n")
  end
  for i = 1, n do tbl.colspecs[i] = {tbl.colspecs[i][1], width[i] / TEXT_PT} end

  -- hücre paragrafları "Table Text" stilinde
  local function restyle(rows)
    for _, row in ipairs(rows) do
      for _, cell in ipairs(row.cells) do
        local blocks = {}
        for _, blk in ipairs(cell.contents) do
          if blk.t == "Plain" then blk = pandoc.Para(blk.content) end
          table.insert(blocks, blk)
        end
        -- boş hücre de stilli bir paragraf alsın: yoksa 12 pt / 1,5 satırlık varsayılan paragraf satırı büyütür
        -- (pandoc boş paragrafı stilsiz yazdığı için içine sıfır genişlikli boşluk konur)
        if #blocks == 0 then blocks = {pandoc.Para({pandoc.Str("\u{200B}")})} end
        cell.contents = {pandoc.Div(blocks, {["custom-style"] = "Table Text"})}
      end
    end
  end
  restyle(tbl.head.rows)
  for _, b in ipairs(tbl.bodies) do restyle(b.head); restyle(b.body) end
  restyle(tbl.foot.rows)
  return tbl
end

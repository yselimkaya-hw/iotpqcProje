# Rapor taslağını derler: make  (pdflatex + bibtex; texlive'ın IEEEtran ve babel-turkish paketleri gerekir)
# Temizlik: make clean
main.pdf: main.tex references.bib sections/*.tex
	pdflatex -interaction=nonstopmode -halt-on-error main.tex
	bibtex main
	pdflatex -interaction=nonstopmode -halt-on-error main.tex
	pdflatex -interaction=nonstopmode -halt-on-error main.tex

clean:
	rm -f main.aux main.bbl main.blg main.log main.out main.pdf

.PHONY: clean

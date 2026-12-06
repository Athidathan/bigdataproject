# Team 32 course project report

Open `Team32_Project_Report.pdf` for the submission. The contents page links to the midsemester investigation, the end-semester investigation and the reference appendix. The last 25 pages reproduce the submitted midsemester report at its original page size.

## Rebuild the PDF

Extract the source archive into one directory. For the submission build, use a working pdfLaTeX installation and Python with pypdf 7.2. From the source directory run the following command. It resolves the manuscript references, then appends the original PDF pages including their hyperlink annotations.

```sh
python build.py
```

For a LaTeX-only build, compile `main.tex` three times with pdfLaTeX or select it as the main file on Overleaf. This embeds the reference pages as graphics, so their original interactive annotations are available in the submission build.

The archive includes the chapter sources, all eleven figures used by the manuscript and the original PDF under `reference/`. The figures and experimental results are frozen to the reported run. To reproduce the experiments from the data exports, see `endsem/README.md` in the project repository.

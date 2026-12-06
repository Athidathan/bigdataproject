"""Typeset the report, then append the submitted PDF with its original links."""

from pathlib import Path
import subprocess
import tempfile
from uuid import uuid4

from pypdf import PdfReader, PdfWriter


def build():
    root = Path(__file__).resolve().parent
    name = "Team32_Project_Report"
    archive = PdfReader(root / "reference" / "Team32_MidSemreview.pdf")
    with tempfile.TemporaryDirectory(dir=root) as directory:
        work = Path(directory)
        command = [
            "pdflatex", "-no-shell-escape", "-halt-on-error",
            "-interaction=nonstopmode", f"-jobname={name}",
            f"-output-directory={work}", r"\def\externalarchive{1}\input{main.tex}",
        ]
        for _ in range(3):
            subprocess.run(command, cwd=root, check=True)
        manuscript = PdfReader(work / f"{name}.pdf")
        writer = PdfWriter(clone_from=manuscript)
        writer.append(archive, import_outline=False)
        # Inherit the submission folder's Windows permissions for the delivered file.
        final = root / f".submission-{uuid4().hex}.pdf"
        try:
            writer.write(final)
            if len(PdfReader(final).pages) != len(manuscript.pages) + len(archive.pages):
                raise RuntimeError("The final page count differs from the two inputs")
            final.replace(root / f"{name}.pdf")
        finally:
            final.unlink(missing_ok=True)


if __name__ == "__main__":
    build()

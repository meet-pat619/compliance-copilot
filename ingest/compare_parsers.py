import time, pymupdf, pdfplumber

FILES = [
    "fema-deposits-and-accounts.pdf",
    "cb-kcc-scheme-2026.pdf",
    "pub-payment-systems-report-2026-h1.pdf",
    "cb-compliance-function-2026.pdf",
    "pay-e-mandate-framework-2026.pdf",
]

for name in FILES:
    path = f"data/raw/{name}"

    t = time.time()
    with pymupdf.open(path) as doc:
        fitz_text = "".join(page.get_text() for page in doc)
    t_fitz = time.time() - t

    t = time.time()
    n_tables, plumb_text = 0, ""
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            plumb_text += page.extract_text() or ""
            n_tables += len(page.find_tables())
    t_plumb = time.time() - t

    print(f"{name}\n  PyMuPDF   {t_fitz:5.1f}s  {len(fitz_text):>7} chars"
          f"\n  pdfplumber{t_plumb:5.1f}s  {len(plumb_text):>7} chars  {n_tables} tables\n")
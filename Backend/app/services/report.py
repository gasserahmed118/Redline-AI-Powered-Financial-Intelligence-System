from io import BytesIO
try:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
except Exception:  # pragma: no cover
    letter = None
    canvas = None
def render_markdown(title:str, claims:list[str])->str:
    return "# "+title+"\n\n"+"\n".join(f"- {c}" for c in claims)+"\n"
def render_pdf(title:str, lines:list[str])->bytes:
    if canvas is None or letter is None:
        raise RuntimeError("reportlab is required for PDF report generation")
    buf=BytesIO(); c=canvas.Canvas(buf,pagesize=letter); y=750; c.drawString(72,y,title); y-=30
    for line in lines:
        c.drawString(72,y,line[:95]); y-=16
        if y<72: c.showPage(); y=750
    c.save(); return buf.getvalue()

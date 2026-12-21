from pydantic import TypeAdapter
from app.schemas.citations import Citation
def test_discriminated_citation_union():
    data={"kind":"section_fallback","document_id":1,"url":"https://www.sec.gov/a","section_heading":"Item 1A","text_span":{"start":0,"end":4,"quote":"risk"},"note":"fallback"}
    assert TypeAdapter(Citation).validate_python(data).kind == "section_fallback"

from pydantic import TypeAdapter

from app.schemas.citations import Citation, EdgarHtmlCitation, PdfCitation, SectionCitation


def test_pdf_citation_validates_with_page():
    citation = PdfCitation.model_validate(
        {
            "kind": "pdf",
            "document_id": 1,
            "url": "https://www.sec.gov/files/sample.pdf",
            "page": 12,
            "text_span": {"start": 0, "end": 4, "quote": "risk"},
            "content_hash": "sha256:pdf",
        }
    )

    assert citation.kind == "pdf"
    assert citation.page == 12


def test_edgar_html_citation_validates_without_invented_page():
    citation = EdgarHtmlCitation.model_validate(
        {
            "kind": "edgar_html",
            "accession": "0000000000-24-000001",
            "url": "https://www.sec.gov/Archives/edgar/data/1/sample.htm",
            "form_type": "10-K",
            "filing_date": "2024-02-01",
            "section_heading": "Item 1A",
            "text_span": {"start": 10, "end": 20, "quote": "risk factor"},
            "span_hash": "sha256:html",
            "page": 99,
        }
    )

    assert citation.kind == "edgar_html"
    assert "page" not in citation.model_dump()


def test_section_fallback_citation_validates_through_union():
    data = {
        "kind": "section_fallback",
        "document_id": 2,
        "url": "https://www.sec.gov/Archives/edgar/data/1/sample.htm",
        "section_heading": "Item 7",
        "text_span": {"start": 0, "end": 9, "quote": "liquidity"},
        "note": "Stable page and DOM anchors unavailable.",
    }

    citation = TypeAdapter(Citation).validate_python(data)

    assert isinstance(citation, SectionCitation)

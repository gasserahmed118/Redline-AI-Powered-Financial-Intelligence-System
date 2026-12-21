from typing import Annotated, Literal
from pydantic import BaseModel, Field, HttpUrl
class TextSpan(BaseModel):
    start:int
    end:int
    quote:str
class PdfCitation(BaseModel):
    kind:Literal["pdf"]="pdf"
    document_id:int
    url:HttpUrl|str
    page:int
    bbox:dict[str,float]|None=None
    text_span:TextSpan
    content_hash:str
class EdgarHtmlCitation(BaseModel):
    kind:Literal["edgar_html"]="edgar_html"
    accession:str
    url:HttpUrl|str
    form_type:str
    filing_date:str
    section_heading:str
    text_span:TextSpan
    span_hash:str
    dom_anchor:str|None=None
class SectionCitation(BaseModel):
    kind:Literal["section_fallback"]="section_fallback"
    document_id:int
    url:HttpUrl|str
    section_heading:str
    text_span:TextSpan
    note:str
Citation=Annotated[PdfCitation|EdgarHtmlCitation|SectionCitation,Field(discriminator="kind")]

from app.services.diff import section_aligned_diff
from app.services.parser import ParsedSection
def test_section_diff_detects_modification():
    old=[ParsedSection("Item 1A","1A","old risk",0,8)]
    new=[ParsedSection("Item 1A","1A","new risk",0,8)]
    assert section_aligned_diff(old,new)[0].change_type == "modified"

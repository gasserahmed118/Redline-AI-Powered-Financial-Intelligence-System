from app.security.sanitize import sanitize_text
def test_sanitize_strips_zero_width_tags_and_caps():
    assert sanitize_text("<b>a</b>​", max_length=1) == "a"

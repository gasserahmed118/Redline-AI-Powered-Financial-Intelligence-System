from app.security.taint import Tainted, is_tainted
def test_taint_wrapper_maps_value():
    t=Tainted("a","fixture").map(str.upper)
    assert t.value == "A" and is_tainted(t)

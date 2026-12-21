from app.security.ssrf import is_url_allowed
def test_ssrf_blocks_private_and_allows_sec(monkeypatch):
    monkeypatch.setattr("socket.getaddrinfo", lambda host, port: [(None,None,None,None,("34.1.1.1",0))])
    assert is_url_allowed("https://www.sec.gov/files/company_tickers.json")
    assert not is_url_allowed("http://127.0.0.1/admin")

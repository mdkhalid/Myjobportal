from app.modules.portals.service import DEFAULT_ADAPTERS, normalize_domain


def test_normalize_domain_from_url_and_host() -> None:
    assert normalize_domain("https://www.greenhouse.io/jobs/123?x=1") == "greenhouse.io"
    assert normalize_domain("Greenhouse.IO") == "greenhouse.io"
    assert normalize_domain("lever.co:8443/apply") == "lever.co"
    assert normalize_domain("www.ashbyhq.com/careers") == "ashbyhq.com"


def test_default_adapters_are_unique_pilot_domains() -> None:
    domains = [adapter["domain"] for adapter in DEFAULT_ADAPTERS]
    assert len(domains) == len(set(domains))
    assert "greenhouse.io" in domains
    for adapter in DEFAULT_ADAPTERS:
        assert adapter["config"]["tos_review_status"] == "not_recorded"

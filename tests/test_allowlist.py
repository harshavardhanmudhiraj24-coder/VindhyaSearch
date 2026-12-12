
import unittest

from crawler.allowlist import DomainAllowlist


class TestDomainAllowlist(unittest.TestCase):

    def setUp(self):
        self.allowlist = DomainAllowlist([
            "https://ncert.nic.in/",
            "https://www.iisc.ac.in/",
            "https://developer.mozilla.org/",
        ])

    def test_approved_domain_is_allowed(self):
        self.assertTrue(
            self.allowlist.allows("https://ncert.nic.in/books/")
        )

    def test_unapproved_domain_is_blocked(self):
        self.assertFalse(
            self.allowlist.allows("https://youtube.com/")
        )

    def test_unapproved_subdomain_is_blocked(self):
        self.assertFalse(
            self.allowlist.allows("https://other.ncert.nic.in/")
        )

    def test_different_domain_suffix_is_blocked(self):
        self.assertFalse(
            self.allowlist.allows("https://ncert.nic.in.example.com/")
        )

    def test_http_is_allowed_for_approved_host(self):
        self.assertTrue(
            self.allowlist.allows("http://ncert.nic.in/")
        )

    def test_invalid_scheme_is_blocked(self):
        self.assertFalse(
            self.allowlist.allows("ftp://ncert.nic.in/")
        )

    def test_nonstandard_port_is_blocked(self):
        self.assertFalse(
            self.allowlist.allows("https://ncert.nic.in:8080/")
        )

    def test_credentials_are_blocked(self):
        self.assertFalse(
            self.allowlist.allows(
                "https://user@ncert.nic.in/"
            )
        )

    def test_empty_allowlist_is_rejected(self):
        with self.assertRaises(ValueError):
            DomainAllowlist([])

    def test_hostname_case_is_normalized(self):
        self.assertTrue(
            self.allowlist.allows("https://NCERT.NIC.IN/")
        )


if __name__ == "__main__":
    unittest.main()

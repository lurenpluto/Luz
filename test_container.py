import unittest

from server import BuckyAuth


class ContainerIdentityTests(unittest.TestCase):
    def test_host_gateway_requires_explicit_runtime_selection(self):
        for host in ("host.wslc.internal", "host.docker.internal"):
            endpoint = f"http://{host}:4020/kapi/control-panel"
            with self.assertRaises(ValueError):
                BuckyAuth("owner", endpoint)
            self.assertEqual(BuckyAuth("owner", endpoint, host_gateway=host).endpoint.hostname, host)

    def test_arbitrary_identity_server_is_rejected(self):
        for host in ("example.com", "192.168.1.8"):
            with self.assertRaises(ValueError):
                BuckyAuth("owner", f"http://{host}:4020/kapi/control-panel", host_gateway=host)

    def test_gateway_selection_does_not_bypass_owner_verification(self):
        auth = BuckyAuth("owner", "http://host.wslc.internal:4020/kapi/control-panel",
                         host_gateway="host.wslc.internal")
        self.assertFalse(auth.allowed(""))
        self.assertFalse(auth.allowed("x" * 16385))


if __name__ == "__main__":
    unittest.main()

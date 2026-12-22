"""Explicit destination selection. No credentials or network are used."""
import unittest
from unittest.mock import patch
from supervoid_engine_local import sync
from supervoid_engine_local.cli import parser

class PortTests(unittest.TestCase):
    def test_port_bounds(self):
        for value in (None, True, 0, 1023, 65536, "28766"):
            with self.subTest(value=value), self.assertRaises(Exception):
                sync.validate_port(value)
        for value in (1024, 8766, 28766, 65535):
            self.assertEqual(sync.validate_port(value), value)

    def test_no_implicit_destination(self):
        with patch.object(sync, "HTTPConnection") as connection:
            with self.assertRaises(Exception):
                sync.sync_exchange(b"", "unused")
            connection.assert_not_called()

    def test_connection_uses_only_selected_loopback(self):
        with patch.object(sync, "HTTPConnection") as connection:
            response=connection.return_value.getresponse.return_value
            response.status=201
            response.getheader.return_value="application/json"
            response.read.return_value=b'{}'
            sync.loopback_request(sync.PREFIX,"unused",b"{}",portal_port=28766)
            connection.assert_called_once_with("127.0.0.1",28766,timeout=15)
            connection.return_value.close.assert_called_once()

    def test_cli_requires_port(self):
        args=["sync-fixture","--workspace","w","--project","p","--run","r","--portal-project","s"]
        from contextlib import redirect_stderr
        from io import StringIO
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            parser().parse_args(args)
        self.assertEqual(parser().parse_args(args+["--portal-port","28766"]).portal_port,28766)

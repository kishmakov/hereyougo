import unittest
import urllib.error
from unittest.mock import patch

import hereyougo


class TelegramTests(unittest.TestCase):
    @patch("hereyougo._client.PORT", 8080)
    @patch("hereyougo._client.HOST", "192.0.2.1")
    @patch("urllib.request.urlopen")
    def test_telegram_posts_json_to_baked_server(self, urlopen):
        result = hereyougo.telegram("alice", "Val accuracy = 0.95")

        self.assertIsNone(result)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "http://192.0.2.1:8080/telegram")
        self.assertEqual(request.method, "POST")
        self.assertEqual(
            request.data,
            b'{"notification_id": "alice", "text": "Val accuracy = 0.95"}',
        )
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(urlopen.call_args.kwargs, {"timeout": 10})
        urlopen.return_value.close.assert_called_once_with()

    @patch("hereyougo._client.PORT", 8080)
    @patch("hereyougo._client.HOST", "192.0.2.1")
    @patch("urllib.request.urlopen")
    def test_network_error_raises_only_on_request(self, urlopen):
        error = urllib.error.URLError("connection refused")
        urlopen.side_effect = error

        self.assertIsNone(hereyougo.telegram("alice", "done"))
        with self.assertRaises(urllib.error.URLError) as raised:
            hereyougo.telegram("alice", "done", raise_=True)

        self.assertIs(raised.exception, error)

    @patch("hereyougo._client.MAX_MESSAGE_LENGTH", 5)
    @patch("urllib.request.urlopen")
    def test_long_message_is_clipped(self, urlopen):
        hereyougo.telegram("alice", "abcdefgh")

        request = urlopen.call_args.args[0]
        self.assertEqual(request.data, b'{"notification_id": "alice", "text": "abcde"}')


if __name__ == "__main__":
    unittest.main()

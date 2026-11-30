"""HTTP client for the HereYouGo notification service."""

import json
import urllib.request

from ._server import HOST, MAX_MESSAGE_LENGTH, PORT  # generated at build time by setup.py


def telegram(
    notification_id: str, message: str, *, timeout: float = 10, raise_: bool = False
) -> None:
    """Send a message to a registered recipient.

    Args:
        notification_id: The registered recipient's ID.
        message: Text to send, clipped to 4096 characters (Telegram's limit).
        timeout: The network timeout in seconds. Defaults to 10.
        raise_: Propagate exceptions if true. Defaults to false.

    Raises:
        urllib.error.HTTPError: If ``raise_`` is true and the server returns an HTTP error.
        urllib.error.URLError: If ``raise_`` is true and urllib reports a network error.
        TimeoutError: If ``raise_`` is true and a socket operation times out directly.
    """
    try:
        request = urllib.request.Request(
            f"http://{HOST}:{PORT}/telegram",
            data=json.dumps(
                {"notification_id": notification_id, "text": message[:MAX_MESSAGE_LENGTH]}
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(request, timeout=timeout).close()
    except Exception:
        if raise_:
            raise

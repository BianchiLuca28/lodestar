"""One retry for a model or embedding call that couldn't reach the endpoint (#262): a refused
connection, a connect timeout or a 5xx answer is sent again once, after a second. Ollama
restarting or loading a model gives exactly these. A read timeout is not retried (a receipt that
takes 300 s must not take 600), nor a 4xx (the request itself is wrong)."""

import time
from collections.abc import Callable

import httpx

WAIT_S = 1.0
_UNREACHED = (httpx.ConnectError, httpx.ConnectTimeout)


class RetryOnce(httpx.BaseTransport):
    def __init__(
        self,
        inner: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._inner = inner or httpx.HTTPTransport()
        self._sleep = sleep

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        try:
            response = self._inner.handle_request(request)
        except _UNREACHED:
            self._sleep(WAIT_S)
            return self._inner.handle_request(request)
        if response.status_code >= 500:
            response.close()
            self._sleep(WAIT_S)
            return self._inner.handle_request(request)
        return response

    def close(self) -> None:
        self._inner.close()


def retrying_client(inner: httpx.BaseTransport | None = None) -> httpx.Client:
    """The HTTP client the model clients use; their own timeouts still apply per request."""
    return httpx.Client(transport=RetryOnce(inner))

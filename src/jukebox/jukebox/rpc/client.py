"""
Client for the Jukebox RPC interface

Sends RPC requests to the HTTP RPC endpoint of the Jukebox API (``POST /api/v1/rpc``).
For the request format see :mod:`jukebox.rpc.processor`.
"""
import json
import logging
import urllib.error
import urllib.request
from typing import (List, Dict, Optional)

DEFAULT_ADDRESS = 'http://localhost:5556/api/v1/rpc'
DEFAULT_TIMEOUT = 10


class RpcClient:
    def __init__(self, address: str = DEFAULT_ADDRESS, *,
                 default_ignore_response: bool = False, default_ignore_errors: bool = False,
                 timeout: float = DEFAULT_TIMEOUT, logger=None):
        """
        :param address: URL of the RPC endpoint, e.g. ``http://localhost:5556/api/v1/rpc``
        :param timeout: Seconds to wait for the response
        """
        self.logger = logger
        if logger is None:
            self.logger = logging.getLogger('jb.rpc.client')
        if not address.startswith(('http://', 'https://')):
            raise ValueError(f"Unsupported RPC address '{address}': expected an http:// URL "
                             f"like '{DEFAULT_ADDRESS}'")
        # Default values for enqueue behaviour
        self.default_ignore_errors = default_ignore_errors
        self.default_ignore_response = default_ignore_response
        self.timeout = timeout
        self._address = address
        self.logger.debug(f"RPC Client initialized on '{address}'")

    @property
    def address(self):
        return self._address

    def _post(self, request) -> dict:
        http_request = urllib.request.Request(
            self._address,
            data=json.dumps(request).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            with urllib.request.urlopen(http_request, timeout=self.timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            # Requests the server rejects (e.g. too large) carry their reason as JSON
            try:
                server_response = json.loads(error.read())
            except ValueError:
                raise error from None
            message = server_response.get('error') if isinstance(server_response, dict) else None
            if isinstance(message, str):
                return {'error': {'code': error.code, 'message': message}}
            if isinstance(message, dict):
                return server_response
            raise error from None

    def enque_raw(self, request, ignore_response: Optional[bool] = None, ignore_errors: Optional[bool] = None):
        if ignore_response is None:
            ignore_response = self.default_ignore_response
        if ignore_errors is None:
            ignore_errors = self.default_ignore_errors

        if ignore_response is False and 'id' not in request:
            request['id'] = True

        self.logger.debug(f"Send: {request}")

        try:
            server_response = self._post(request)
        except Exception as e:
            if ignore_errors is False:
                raise e
            self.logger.error(f"While waiting for server response: {e}")
            return None
        if 'error' in server_response:
            if ignore_errors is False:
                raise Exception(server_response['error'].get('message', 'No error message provided'))
            self.logger.debug("Ignored response error: "
                              f"{server_response['error'].get('message', 'No error message provided')}")
            return None
        if ignore_response is True:
            return None
        return server_response['result']

    def enque(self, package: str, plugin: str, method: Optional[str] = None,
              args: Optional[List] = None, kwargs: Optional[Dict] = None,
              ignore_response: Optional[bool] = None,
              ignore_errors: Optional[bool] = None):
        request = {'package': package, 'plugin': plugin}
        if method is not None:
            request['method'] = method
        if args is not None:
            request['args'] = args
        if kwargs is not None:
            request['kwargs'] = kwargs
        return self.enque_raw(request, ignore_response, ignore_errors)

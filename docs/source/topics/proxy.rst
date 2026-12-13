Proxy Settings
==============

pyroblack supports proxies with and without authentication. This feature allows pyroblack to exchange data with Telegram
through an intermediate SOCKS 4/5 or HTTP (CONNECT) proxy server. Classic MTProxy obfuscated2 transport is also
supported for 16-byte hex/base64 secrets.

.. contents:: Contents
    :backlinks: none
    :depth: 1
    :local:

-----

Usage
-----

To use pyroblack with a proxy, use the *proxy* parameter in the Client class. If your proxy doesn't require authorization
you can omit ``username`` and ``password``.

.. code-block:: python

    from pyrogram import Client

    proxy = {
        "scheme": "socks5",  # "socks4", "socks5" and "http" are supported
        "hostname": "11.22.33.44",
        "port": 1234,
        "username": "username",
        "password": "password"
    }

   app = Client("my_account", proxy=proxy)

   app.run()


MTProxy
-------

Classic MTProxy uses the proxy endpoint as the TCP destination and carries MTProto inside an obfuscated2 stream.
Configure it with a ``mtproxy`` scheme and the proxy secret. Secrets are decoded as hex or base64/base64url and are not
written to connection logs.

.. code-block:: python

    proxy = {
        "scheme": "mtproxy",
        "hostname": "11.22.33.44",
        "port": 443,
        "secret": "0123456789abcdef0123456789abcdef",
    }

    app = Client("my_account", proxy=proxy)
    app.run()

Plain 16-byte secrets use abridged obfuscated2 framing. ``dd``-prefixed 17-byte secrets use random-padded intermediate
framing. ``ee`` secrets additionally perform the TDLib-compatible fake-TLS greeting and carry the stream inside TLS-like
records.

WEB relay
---------

The tdesktop-compatible hosted WEB relay carrier is available with ``scheme="web"``. It uses the canonical relay
hostname, derived bridge capability, framed uplink posts, long-poll downlink, flow-control windows, ping/pong and
session teardown from the WEB proxy plan. It accepts plain or ``dd`` MTProxy secrets; ``ee`` fake-TLS is meaningless on
this carrier because the relay does not add the inner fake-TLS records.

.. code-block:: python

    proxy = {
        "scheme": "web",
        "hostname": "relay.example.com",
        "secret": "0123456789abcdef0123456789abcdef",
    }

    app = Client("my_account", proxy=proxy)
    app.run()

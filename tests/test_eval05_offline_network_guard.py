"""Exercise the preflight guard in an isolated interpreter."""

import os
import subprocess
import sys


def test_loopback_proxy_and_unix_socket_rejected_but_registered_fixture_allowed():
    script = r'''
import socket
from benchmark.pace_research.eval05_preflight import PreflightError, install_network_guard

server = socket.socket()
server.bind(("127.0.0.1", 0))
server.listen()
port = server.getsockname()[1]
blocked = install_network_guard()
for family, address in [(socket.AF_INET, ("127.0.0.1", port)),
                        (socket.AF_UNIX, "/tmp/pace-proxy-not-created.sock")]:
    client = socket.socket(family)
    try:
        client.connect(address)
        raise AssertionError("unexpected connection")
    except PreflightError:
        pass
    finally:
        client.close()
assert len(blocked) == 2
try:
    socket.getaddrinfo("example.invalid", 443)
    raise AssertionError("external DNS unexpectedly allowed")
except PreflightError:
    pass
assert len(blocked) == 3
install_network_guard._allowed_ports.add(port)
client = socket.socket()
client.connect(("127.0.0.1", port))
accepted, _ = server.accept()
accepted.close()
client.close()
server.close()
install_network_guard._active = None
'''
    env = dict(os.environ, LITELLM_LOCAL_MODEL_COST_MAP="True")
    result = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr

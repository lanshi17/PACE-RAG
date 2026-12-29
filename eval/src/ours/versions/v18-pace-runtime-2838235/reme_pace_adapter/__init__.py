"""Legacy ReMe-era compatibility shim.

Only the frozen v1-v5 design replay modules and verifiers still import
``reme_pace_adapter.facets``; its bytes stay unchanged because protocol v3
binds their SHA-256. Current runtime code uses ``pace_runtime``.
"""

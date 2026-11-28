"""GridGuard engine: grid geometry, change layers, explainers, states and the decision path."""

# Verify TLS against the operating system's trusted roots (Petri's decision of 28.11.2026): MML's and SYKE's
# services use Telia's TLS root v3, which the certificate bundle of uv's Python lacks. Certificates are still
# verified, against the roots the operating system trusts.
try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:  # pragma: no cover
    pass

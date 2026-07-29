"""Self-signed HTTPS cert generation for serving the Gradio app over the LAN.

Rerun's web viewer uses WebGPU, which browsers only expose in a secure
context (https://, http://localhost, http://127.0.0.1). Serving the app over
plain http://<lan-ip> leaves the viewer blank even though the .rrd file
itself downloads fine. Generating a self-signed cert whose SANs cover the
machine's LAN IP(s) lets other devices on an offline LAN reach the app over
https:// directly, without relying on Gradio's (internet-only) share tunnel.
"""

import datetime
import ipaddress
import socket
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

CERT_VALIDITY_DAYS = 825


def get_lan_ip() -> str:
    """Best-effort primary outbound LAN IP.

    Uses a UDP "connect" purely to make the OS resolve which local interface
    would be used to reach that address - no packet is actually sent, so this
    works even when the target is unreachable (e.g. on an offline LAN).
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def _collect_local_ips() -> set[str]:
    ips: set[str] = {"127.0.0.1", get_lan_ip()}
    try:
        _, _, addrs = socket.gethostbyname_ex(socket.gethostname())
        ips.update(addrs)
    except socket.gaierror:
        pass
    return ips


def _existing_cert_covers(cert_path: Path, ips: set[str]) -> bool:
    try:
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    except (OSError, ValueError):
        return False

    if cert.not_valid_after_utc <= datetime.datetime.now(datetime.timezone.utc):
        return False

    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    covered_ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
    return ips.issubset(covered_ips)


def _generate_cert(cert_path: Path, key_path: Path, ips: set[str]) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "mini-dust3r-local")])
    now = datetime.datetime.now(datetime.timezone.utc)

    san = x509.SubjectAlternativeName(
        [x509.DNSName("localhost")] + [x509.IPAddress(ipaddress.ip_address(ip)) for ip in ips]
    )

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=CERT_VALIDITY_DAYS))
        .add_extension(san, critical=False)
        .sign(key, hashes.SHA256())
    )

    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )


def ensure_self_signed_cert(cert_dir: Path) -> tuple[Path, Path]:
    """Return (cert_path, key_path), generating a new self-signed cert if needed."""
    cert_dir.mkdir(parents=True, exist_ok=True)
    cert_path = cert_dir / "cert.pem"
    key_path = cert_dir / "key.pem"

    ips = _collect_local_ips()

    if cert_path.exists() and key_path.exists() and _existing_cert_covers(cert_path, ips):
        return cert_path, key_path

    _generate_cert(cert_path, key_path, ips)
    return cert_path, key_path

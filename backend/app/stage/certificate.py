# Copyright (c) 2026 anyplan75. All rights reserved.
"""팀원 기기에서 오프라인 새로고침을 쓰기 위한 HTTPS 인증서.

이 컴퓨터 전용 인증 기관을 하나 만들고, 팀원 기기가 그것을 믿게 합니다. 개인 열쇠는 비밀 폴더에만
있고 깃허브에 올라가지 않습니다. 열쇠가 새어 나가도 다른 웹사이트를 흉내 내지 못하도록 집과
공연장 안의 주소에만 쓸 수 있게 제한합니다.
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

_AUTHORITY_DAYS = 3650
# 아이폰은 이보다 오래 쓰는 서버 인증서를 믿지 않습니다.
_SERVER_DAYS = 397
_RENEW_BEFORE = timedelta(days=30)
_LAN = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")


@dataclass(frozen=True)
class Certificates:
    authority: Path
    server: Path
    server_key: Path


def prepare_certificates(folder: Path, address: str) -> Certificates:
    """인증 기관은 한 번만 만들고, 주소가 바뀌면 서버 인증서만 새로 만듭니다."""
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    files = Certificates(folder / "ca.crt", folder / "server.crt", folder / "server.key")
    authority_key = folder / "ca.key"
    if not (files.authority.is_file() and authority_key.is_file()):
        _create_authority(files.authority, authority_key)
        files.server.unlink(missing_ok=True)
    if not (files.server_key.is_file() and _usable(files.server, address)):
        _create_server(files, authority_key, address)
    return files


def _usable(path: Path, address: str) -> bool:
    if not path.is_file():
        return False
    certificate = x509.load_pem_x509_certificate(path.read_bytes())
    names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    fresh = certificate.not_valid_after_utc - _RENEW_BEFORE > datetime.now(UTC)
    return fresh and ipaddress.ip_address(address) in names.get_values_for_type(x509.IPAddress)


def _create_authority(path: Path, key_path: Path) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ScoreForge AI 합주 세션")])
    limits = [x509.IPAddress(ipaddress.ip_network(text)) for text in _LAN]
    certificate = (
        _builder(name, name, key.public_key(), _AUTHORITY_DAYS)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(_usage(sign_certificates=True), critical=True)
        .add_extension(
            x509.NameConstraints(
                permitted_subtrees=limits,
                # 이름으로 된 주소(웹사이트)에는 아예 쓸 수 없게 합니다.
                excluded_subtrees=[x509.DNSName("")],
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    _write_key(key_path, key)
    path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))


def _create_server(files: Certificates, authority_key: Path, address: str) -> None:
    authority = x509.load_pem_x509_certificate(files.authority.read_bytes())
    signer = serialization.load_pem_private_key(authority_key.read_bytes(), password=None)
    assert isinstance(signer, ec.EllipticCurvePrivateKey)
    key = ec.generate_private_key(ec.SECP256R1())
    # 이름 칸에 주소를 적으면 웹사이트 이름으로 여겨 위의 제한에 걸립니다. 주소는 아래에만 적습니다.
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ScoreForge AI 서버")])
    certificate = (
        _builder(name, authority.subject, key.public_key(), _SERVER_DAYS)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(_usage(sign_certificates=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(address))]),
            critical=False,
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(authority.public_key()),
            critical=False,
        )
        .sign(signer, hashes.SHA256())
    )
    _write_key(files.server_key, key)
    files.server.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))


def _builder(
    subject: x509.Name, issuer: x509.Name, key: ec.EllipticCurvePublicKey, days: int
) -> x509.CertificateBuilder:
    start = datetime.now(UTC) - timedelta(hours=1)
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(start + timedelta(days=days))
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key), critical=False)
    )


def _usage(sign_certificates: bool) -> x509.KeyUsage:
    return x509.KeyUsage(
        digital_signature=not sign_certificates,
        key_cert_sign=sign_certificates,
        crl_sign=sign_certificates,
        content_commitment=False,
        key_encipherment=False,
        data_encipherment=False,
        key_agreement=False,
        encipher_only=False,
        decipher_only=False,
    )


def _write_key(path: Path, key: ec.EllipticCurvePrivateKey) -> None:
    content = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    path.unlink(missing_ok=True)
    # 다른 사용자가 잠깐이라도 읽지 못하게 처음부터 권한을 좁혀서 만듭니다.
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(content)

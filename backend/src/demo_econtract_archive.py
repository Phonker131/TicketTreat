"""Restricted single-record encrypted archival export, NOT a web endpoint.
Run only with an approved read-only DB role and external archival recipient key.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from demo_econtracts import ContractEvidence, canonical, evidence_valid

def encrypt_record(record, public_pem, expected_fingerprint):
    if not evidence_valid(record):
        raise ValueError("archive_evidence_invalid")
    public = serialization.load_pem_public_key(public_pem)
    if not isinstance(public, rsa.RSAPublicKey) or public.key_size < 3072:
        raise ValueError("archive_key_invalid")
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    fingerprint = hashlib.sha256(der).hexdigest()
    if not expected_fingerprint or fingerprint != expected_fingerprint:
        raise ValueError("archive_recipient_not_approved")
    payload = canonical({"evidence_id":record.id, "acceptance_id":record.acceptance_id,
        "owner_account_id":record.owner_account_id, "approval_id":record.approval_id,
        "version":record.version, "evidence_json":record.evidence_json,
        "evidence_sha256":record.evidence_sha256,"pdf_sha256":record.pdf_sha256,
        "seal_key_id":record.seal_key_id,"seal_hmac":record.seal_hmac,
        "pdf_base64":base64.b64encode(bytes(record.pdf_bytes)).decode("ascii")}).encode("utf-8")
    key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    header = canonical({"format":"tt-econtract-archive-v1","recipient_key_sha256":fingerprint})
    ciphertext = AESGCM(key).encrypt(nonce, payload, header.encode("utf-8"))
    wrapped = public.encrypt(key,padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),
                                algorithm=hashes.SHA256(),label=None))
    enc = lambda value:base64.b64encode(value).decode("ascii")
    return canonical({"header":header,"nonce":enc(nonce),"wrapped_key":enc(wrapped),"ciphertext":enc(ciphertext)}).encode("utf-8")

def main():
    parser=argparse.ArgumentParser(description="Export one verified contract to the approved independent archive")
    parser.add_argument("--evidence-id",type=int,required=True)
    parser.add_argument("--public-key",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.evidence_id <= 0 or os.getenv("TT_ECONTRACT_ARCHIVE_EXPORT_ENABLED") != "YES":
        raise SystemExit("archive export disabled")
    from db.session import SessionLocal
    with SessionLocal() as db:
        row=db.get(ContractEvidence,args.evidence_id)
        if row is None:
            raise SystemExit("archive evidence not found")
        encrypted=encrypt_record(row,args.public_key.read_bytes(),os.getenv("TT_ECONTRACT_ARCHIVE_PUBLIC_KEY_SHA256"))
    fd=os.open(str(args.output),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"wb") as stream:
        stream.write(encrypted)
        stream.flush()
        os.fsync(stream.fileno())
    print("Encrypted archive exported; store and verify through independent approved service.")

if __name__=="__main__":
    main()

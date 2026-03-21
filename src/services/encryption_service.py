"""Encryption service for securing CSV output.

This module provides hybrid encryption using AES for data encryption
and RSA for key encryption, ensuring secure transmission of CSV data.
"""

import base64
import logging
import os

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend

from src.exceptions import EncryptionError

logger = logging.getLogger(__name__)


class EncryptionService:
    """Service for encrypting data using hybrid encryption.

    Uses AES-256-GCM for data encryption and RSA-OAEP for key encryption.
    This approach allows efficient encryption of large data while maintaining
    security through asymmetric key exchange.

    Attributes:
        public_key: RSA public key for encrypting the AES key.

    Example:
        >>> service = EncryptionService(public_key_pem)
        >>> encrypted_csv = service.encrypt_for_enclave("sensitive,data\\n1,2")
        >>> print(len(encrypted_csv))
    """

    def __init__(self, public_key_pem: str) -> None:
        """Initialize the encryption service.

        Args:
            public_key_pem: RSA public key in PEM format.

        Raises:
            EncryptionError: If the public key is invalid.
        """
        self.public_key = self._load_public_key(public_key_pem)

    def _load_public_key(self, public_key_pem: str) -> rsa.RSAPublicKey:
        """Load and validate the RSA public key.

        Args:
            public_key_pem: Public key string (PEM format).

        Returns:
            RSA public key object.

        Raises:
            EncryptionError: If the key is invalid or cannot be loaded.
        """
        try:
            # Handle key with or without PEM headers
            key_str = public_key_pem.strip()
            if not key_str.startswith("-----BEGIN"):
                # Assume it's raw base64, wrap in PEM headers
                key_str = f"-----BEGIN PUBLIC KEY-----\n{key_str}\n-----END PUBLIC KEY-----"

            public_key = serialization.load_pem_public_key(
                key_str.encode("utf-8"),
                backend=default_backend()
            )

            if not isinstance(public_key, rsa.RSAPublicKey):
                raise EncryptionError("Provided key is not an RSA public key")

            logger.debug(f"Loaded RSA public key with {public_key.key_size} bits")
            return public_key

        except ValueError as e:
            logger.error(f"Invalid public key format: {e}")
            raise EncryptionError(
                "Invalid public key format",
                details={"error": str(e)}
            ) from e
        except Exception as e:
            logger.error(f"Failed to load public key: {e}")
            raise EncryptionError(
                f"Failed to load public key: {str(e)}"
            ) from e

    def encrypt_for_enclave(self, plaintext: str) -> str:
        """Encrypt plaintext using hybrid encryption matching enclave format.

        Uses AES-256-CBC (instead of GCM) for compatibility with enclave decryption.
        Returns a single base64 string: encrypted_aes_key + iv + aes_encrypted_data

        Args:
            plaintext: The string data to encrypt.

        Returns:
            Base64-encoded combined payload compatible with enclave decryption.

        Raises:
            EncryptionError: If encryption fails.
        """
        from cryptography.hazmat.primitives import padding as sym_padding

        logger.info(f"Encrypting {len(plaintext)} bytes for enclave")

        try:
            # Generate random AES key and IV (16 bytes for CBC)
            aes_key = os.urandom(32)  # 256-bit AES key
            iv = os.urandom(16)  # 128-bit IV for CBC

            # Encrypt data with AES-256-CBC
            cipher = Cipher(
                algorithms.AES(aes_key),
                modes.CBC(iv),
                backend=default_backend()
            )
            encryptor = cipher.encryptor()

            # Pad data to AES block size (16 bytes)
            padder = sym_padding.PKCS7(128).padder()
            data_bytes = plaintext.encode("utf-8")
            padded_data = padder.update(data_bytes) + padder.finalize()

            ciphertext = encryptor.update(padded_data) + encryptor.finalize()

            # Encrypt AES key with RSA-OAEP
            encrypted_key = self.public_key.encrypt(
                aes_key,
                padding.OAEP(
                    mgf=padding.MGF1(algorithm=hashes.SHA256()),
                    algorithm=hashes.SHA256(),
                    label=None
                )
            )

            # Combine: encrypted_aes_key + iv + ciphertext
            combined_data = encrypted_key + iv + ciphertext

            # Base64 encode
            result = base64.b64encode(combined_data).decode("utf-8")

            logger.info(
                f"CSV encrypted for enclave: {len(ciphertext)} bytes ciphertext, "
                f"{len(result)} bytes base64"
            )

            return result

        except Exception as e:
            logger.error(f"Failed to encrypt for enclave: {e}")
            raise EncryptionError(
                f"Encryption for enclave failed: {str(e)}"
            ) from e

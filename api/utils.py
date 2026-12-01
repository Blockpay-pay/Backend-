import re
import html
import base64
from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status

# Stellar public keys always start with 'G' and are 56 base32 characters
STELLAR_PUBKEY_REGEX = re.compile(r'^G[A-Z2-7]{55}$')
# Stellar transaction hashes are 64 hexadecimal characters
STELLAR_TX_HASH_REGEX = re.compile(r'^[0-9a-fA-F]{64}$')

# Base32 alphabet used by Stellar strkey encoding
BASE32_ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'


def sanitize_text(text: str, max_length: int = 500) -> str:
    # Remove control characters, trim whitespace and escape HTML entities
    if not text:
        return ''
    cleaned = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(text)).strip()
    cleaned = html.escape(cleaned)
    return cleaned[:max_length]


def validate_stellar_public_key(address: str) -> bool:
    # Validate format and checksum of Stellar G... Ed25519 public key
    if not address or not isinstance(address, str):
        return False

    if not STELLAR_PUBKEY_REGEX.match(address):
        return False

    # Verify checksum if stellar_sdk is available or use pure-python CRC16 check
    try:
        from stellar_sdk import Keypair
        Keypair.from_public_key(address)
        return True
    except Exception:
        # Fallback CRC16-XMODEM validation
        return _verify_stellar_strkey_checksum(address)


def _verify_stellar_strkey_checksum(encoded: str) -> bool:
    # Pure Python RFC4648 base32 decode and CRC16 verification
    try:
        padding = '=' * ((8 - len(encoded) % 8) % 8)
        decoded = base64.b32decode(encoded + padding)
        if len(decoded) != 35:
            return False

        payload = decoded[:-2]
        expected_crc = decoded[-2] | (decoded[-1] << 8)

        # Calculate CRC16-XMODEM
        crc = 0x0000
        for byte in payload:
            crc ^= (byte << 8)
            for _ in range(8):
                if crc & 0x8000:
                    crc = ((crc << 1) ^ 0x1021) & 0xFFFF
                else:
                    crc = (crc << 1) & 0xFFFF

        return crc == expected_crc
    except Exception:
        return False


def validate_tx_hash(tx_hash: str) -> bool:
    # Check if string is a valid 64-character hex transaction hash
    if not tx_hash or not isinstance(tx_hash, str):
        return False
    return bool(STELLAR_TX_HASH_REGEX.match(tx_hash.strip()))


def compute_next_cycle_date(base_date, frequency: str):
    """
    Computes the subsequent payroll cycle date based on schedule frequency.
    Frequencies supported: WEEKLY, BI_WEEKLY, SEMI_MONTHLY, MONTHLY.
    """
    import datetime
    import calendar

    if isinstance(base_date, datetime.datetime):
        base_date = base_date.date()

    freq = frequency.upper()
    if freq == 'WEEKLY':
        return base_date + datetime.timedelta(days=7)
    elif freq == 'BI_WEEKLY':
        return base_date + datetime.timedelta(days=14)
    elif freq == 'SEMI_MONTHLY':
        # Split on 1st and 15th
        if base_date.day < 15:
            return base_date.replace(day=15)
        else:
            # Advance to 1st of next month
            month = base_date.month % 12 + 1
            year = base_date.year + (1 if base_date.month == 12 else 0)
            return datetime.date(year, month, 1)
    elif freq == 'MONTHLY':
        year = base_date.year + (1 if base_date.month == 12 else 0)
        month = base_date.month % 12 + 1
        max_days = calendar.monthrange(year, month)[1]
        day = min(base_date.day, max_days)
        return datetime.date(year, month, day)
    else:
        # Default monthly fallback
        year = base_date.year + (1 if base_date.month == 12 else 0)
        month = base_date.month % 12 + 1
        max_days = calendar.monthrange(year, month)[1]
        day = min(base_date.day, max_days)
        return datetime.date(year, month, day)


def generate_upcoming_cycles(start_date, frequency: str, count: int = 5):
    """
    Generates a list of upcoming cycle dates based on schedule frequency.
    """
    import datetime
    cycles = []
    current = start_date
    if isinstance(current, datetime.datetime):
        current = current.date()

    for _ in range(count):
        cycles.append(current.isoformat())
        current = compute_next_cycle_date(current, frequency)
    return cycles



def custom_exception_handler(exc, context):
    # Standardize DRF exception response format
    response = exception_handler(exc, context)

    if response is not None:
        custom_data = {
            'success': False,
            'status_code': response.status_code,
            'error': 'Request validation or processing error',
            'details': response.data,
        }

        if isinstance(response.data, dict) and 'detail' in response.data:
            custom_data['error'] = str(response.data['detail'])

        response.data = custom_data

    return response

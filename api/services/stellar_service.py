import logging
import base64
import requests
from decimal import Decimal
from django.conf import settings

logger = logging.getLogger('api')


class StellarService:
    # Stellar Testnet interaction service for account balances, transaction verification and wallet signatures
    def __init__(self):
        self.horizon_url = getattr(settings, 'STELLAR_HORIZON_URL', 'https://horizon-testnet.stellar.org').rstrip('/')
        self.network_passphrase = getattr(settings, 'STELLAR_NETWORK_PASSPHRASE', 'Test SDF Network ; September 2015')
        self.usdc_code = getattr(settings, 'USDC_ASSET_CODE', 'USDC')
        self.usdc_issuer = getattr(settings, 'USDC_ISSUER', 'GBBD47IF6LWK7P7MDEVSCWR7DPUWV3NY3DTQEVFL4NAT4AQH3ZLLFLA5')

    def get_account_balances(self, public_key: str) -> dict:
        # Query account balances from Horizon
        url = f"{self.horizon_url}/accounts/{public_key}"
        try:
            resp = requests.get(url, timeout=10)
            if resp.status_code == 404:
                return {
                    'exists': False,
                    'xlm': Decimal('0.0'),
                    'usdc': Decimal('0.0'),
                    'balances': [],
                }
            resp.raise_for_status()
            data = resp.json()

            xlm_balance = Decimal('0.0')
            usdc_balance = Decimal('0.0')

            for b in data.get('balances', []):
                asset_type = b.get('asset_type')
                balance = Decimal(str(b.get('balance', '0')))
                if asset_type == 'native':
                    xlm_balance = balance
                elif b.get('asset_code') == self.usdc_code:
                    usdc_balance = balance

            return {
                'exists': True,
                'xlm': xlm_balance,
                'usdc': usdc_balance,
                'balances': data.get('balances', []),
            }
        except Exception as e:
            logger.error(f"Failed to fetch Stellar account balances for {public_key}: {e}")
            return {
                'exists': False,
                'xlm': Decimal('0.0'),
                'usdc': Decimal('0.0'),
                'balances': [],
                'error': str(e),
            }

    def verify_transaction(self, tx_hash: str) -> dict:
        # Query Horizon to confirm transaction status on-chain
        url = f"{self.horizon_url}/transactions/{tx_hash}"
        try:
            resp = requests.get(url, timeout=10)
            if resp.status_code == 404:
                return {
                    'confirmed': False,
                    'error': 'Transaction hash not found on Stellar Testnet yet.',
                }
            resp.raise_for_status()
            data = resp.json()

            return {
                'confirmed': data.get('successful', False),
                'ledger': data.get('ledger'),
                'created_at': data.get('created_at'),
                'fee_charged': data.get('fee_charged'),
                'source_account': data.get('source_account'),
                'memo': data.get('memo'),
                'raw': data,
            }
        except Exception as e:
            logger.error(f"Error checking transaction {tx_hash} on Horizon: {e}")
            return {
                'confirmed': False,
                'error': str(e),
            }

    def verify_ed25519_signature(self, public_key: str, message_bytes: bytes, signature_bytes: bytes) -> bool:
        # Verify Ed25519 signature using stellar-sdk Keypair
        try:
            from stellar_sdk import Keypair
            kp = Keypair.from_public_key(public_key)
            kp.verify(message_bytes, signature_bytes)
            return True
        except Exception as e:
            logger.warning(f"Signature verification failed for {public_key}: {e}")
            # Try cryptography or nacl as fallback if available
            try:
                from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
                from stellar_sdk import StrKey
                raw_public_key = StrKey.decode_ed25519_public_key(public_key)
                ed_key = Ed25519PublicKey.from_public_bytes(raw_public_key)
                ed_key.verify(signature_bytes, message_bytes)
                return True
            except Exception:
                return False

    def get_explorer_url(self, tx_hash: str) -> str:
        # Format Stellar Expert testnet explorer link
        return f"https://stellar.expert/explorer/testnet/tx/{tx_hash}"

    def build_testnet_payment_payload(self, source_wallet: str, payments: list, memo_text: str = '') -> dict:
        # Build transaction payload structure for Stellar Wallets Kit
        return {
            'network': self.network_passphrase,
            'source': source_wallet,
            'asset': {
                'code': self.usdc_code,
                'issuer': self.usdc_issuer,
            },
            'memo': memo_text[:28] if memo_text else 'BlockPay Payroll',
            'payments': [
                {
                    'destination': p['stellar_address'],
                    'amount': str(p['amount']),
                }
                for p in payments
            ],
        }

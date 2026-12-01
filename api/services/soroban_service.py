import logging
import requests
from decimal import Decimal
from django.conf import settings

logger = logging.getLogger('api')


class SorobanService:
    # Service for interacting with Soroban RPC and contract specifications
    def __init__(self):
        self.rpc_url = getattr(settings, 'STELLAR_SOROBAN_RPC_URL', 'https://soroban-testnet.stellar.org')
        self.contract_id = getattr(settings, 'SOROBAN_PAYROLL_CONTRACT_ID', 'CA2JGGJD5CSYUVKUJKEU6DB74MFNQGNRWIYCOEK2PVMJL4QCOFPOLUIK') or 'CA2JGGJD5CSYUVKUJKEU6DB74MFNQGNRWIYCOEK2PVMJL4QCOFPOLUIK'
        self.usdc_contract_id = getattr(settings, 'SOROBAN_USDC_CONTRACT_ID', 'CBIELTK6YBZJU5UP2WWQEUCYJLPU6QXN3F5M2CD2LMRW6G5N6OOSUSDC')

    def get_health(self) -> dict:
        # Check Soroban RPC node health
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "getHealth"
        }
        try:
            resp = requests.post(self.rpc_url, json=payload, timeout=5)
            resp.raise_for_status()
            return resp.json().get('result', {})
        except Exception as e:
            logger.error(f"Soroban RPC health check failed: {e}")
            return {'status': 'unreachable', 'error': str(e)}

    def build_create_batch_invocation(self, employer: str, recipients_data: list, memo: str) -> dict:
        # Build contract invocation schema for client-side Soroban signing
        return {
            'contractId': self.contract_id,
            'method': 'create_batch',
            'args': {
                'employer': employer,
                'token': self.usdc_contract_id,
                'recipients': [
                    {
                        'recipient': r['stellar_address'],
                        'amount': int(Decimal(str(r['amount'])) * Decimal('10000000')),
                    }
                    for r in recipients_data
                ],
                'memo': memo,
            }
        }

    def build_fund_batch_invocation(self, employer: str, batch_id: int) -> dict:
        # Build contract invocation schema for funding a payroll batch into escrow
        return {
            'contractId': self.contract_id,
            'method': 'fund_batch',
            'args': {
                'employer': employer,
                'batch_id': batch_id,
            }
        }

    def build_create_and_fund_batch_invocation(self, employer: str, recipients_data: list, memo: str) -> dict:
        # Build contract invocation schema for atomically creating and escrow-funding a batch
        return {
            'contractId': self.contract_id,
            'method': 'create_and_fund_batch',
            'args': {
                'employer': employer,
                'token': self.usdc_contract_id,
                'recipients': [
                    {
                        'recipient': r['stellar_address'],
                        'amount': int(Decimal(str(r['amount'])) * Decimal('10000000')),
                    }
                    for r in recipients_data
                ],
                'memo': memo,
            }
        }

    def build_execute_batch_invocation(self, employer: str, batch_id: int) -> dict:
        # Build contract invocation schema for executing a batch
        return {
            'contractId': self.contract_id,
            'method': 'execute_batch',
            'args': {
                'employer': employer,
                'batch_id': batch_id,
            }
        }

    def build_cancel_batch_invocation(self, employer: str, batch_id: int) -> dict:
        # Build contract invocation schema for cancelling a batch (with escrow refund)
        return {
            'contractId': self.contract_id,
            'method': 'cancel_batch',
            'args': {
                'employer': employer,
                'batch_id': batch_id,
            }
        }

    def build_direct_pay_invocation(self, employer: str, recipient: str, amount: Decimal, memo: str) -> dict:
        # Build contract invocation schema for direct one-off settlement
        return {
            'contractId': self.contract_id,
            'method': 'direct_pay',
            'args': {
                'employer': employer,
                'token': self.usdc_contract_id,
                'recipient': recipient,
                'amount': int(Decimal(str(amount)) * Decimal('10000000')),
                'memo': memo,
            }
        }

    def build_pay_invoice_invocation(self, employer: str, recipient: str, amount: Decimal, invoice_id: int, memo: str) -> dict:
        # Build contract invocation schema for on-chain invoice payment (full or partial settlement)
        return {
            'contractId': self.contract_id,
            'method': 'pay_invoice',
            'args': {
                'employer': employer,
                'token': self.usdc_contract_id,
                'recipient': recipient,
                'amount': int(Decimal(str(amount)) * Decimal('10000000')),
                'invoice_id': invoice_id,
                'memo': memo,
            }
        }

    def build_partial_invoice_pay_invocation(self, employer: str, recipient: str, amount: Decimal, invoice_id: int, memo: str) -> dict:
        # 2.0 Explicit partial invoice settlement invocation
        return self.build_pay_invoice_invocation(
            employer=employer,
            recipient=recipient,
            amount=amount,
            invoice_id=invoice_id,
            memo=memo if memo else f"Partial INV-{invoice_id}",
        )

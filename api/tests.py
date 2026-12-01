import datetime
from decimal import Decimal
from unittest.mock import patch
from django.test import TestCase
from django.contrib.auth.models import User
from rest_framework.test import APIClient
from rest_framework import status
from django.conf import settings

from .models import (
    BusinessProfile,
    Recipient,
    PayrollSchedule,
    PayrollScheduleRecipient,
    PayrollRun,
    PayrollItem,
    Invoice,
    InvoicePayment,
    TransactionRecord,
    WalletChallenge,
)


class BlockPayApiTests(TestCase):
    # Comprehensive test suite for BlockPay 2.0 backend API
    def setUp(self):
        self.client = APIClient()
        self.valid_client_key = getattr(settings, 'BLOCKPAY_CLIENT_KEY', 'bp_sec_mvp_2026_stellar_live')

        # Test Stellar addresses (standard 56-char testnet format)
        self.wallet_biz = "GBBD47IF6LWK7P7MDEVSCWR7DPUWV3NY3DTQEVFL4NAT4AQH3ZLLFLA5"
        self.wallet_rec1 = "GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN"
        self.wallet_rec2 = "GBSTRNET7KJY3H5LMN4RTYUIOPASDFGHJKLZXCVBNMQWERTYUIOPASD1"

        # Create user and business
        self.user = User.objects.create_user(username='testbiz', email='biz@blockpay.io', password='Password123!')
        self.business = BusinessProfile.objects.create(
            user=self.user,
            business_name="Acme Web3 Corp",
            stellar_wallet=self.wallet_biz,
        )

        # Obtain token
        from rest_framework.authtoken.models import Token
        self.token = Token.objects.create(user=self.user)

    def _auth_headers(self):
        return {
            'HTTP_X_BLOCKPAY_CLIENT_KEY': self.valid_client_key,
            'HTTP_AUTHORIZATION': f'Token {self.token.key}',
            'HTTP_ORIGIN': 'http://localhost:3000',
        }

    def test_client_lockdown_blocks_missing_key(self):
        # Requests missing the client key must be rejected with 403 Forbidden
        response = self.client.get('/api/dashboard/summary/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn('unauthorized', response.json().get('error', '').lower())

    def test_client_lockdown_blocks_invalid_origin(self):
        # Requests from unapproved origins must be rejected with 403 Forbidden
        response = self.client.get(
            '/api/dashboard/summary/',
            HTTP_X_BLOCKPAY_CLIENT_KEY=self.valid_client_key,
            HTTP_ORIGIN='https://malicious-phishing-site.com',
            HTTP_AUTHORIZATION=f'Token {self.token.key}',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_business_registration_and_login(self):
        # Register a new business account
        reg_payload = {
            'username': 'newbusiness',
            'email': 'new@blockpay.io',
            'password': 'SecurePassword456!',
            'business_name': 'Solidity to Soroban Ltd',
            'stellar_wallet': self.wallet_biz,
        }
        res_reg = self.client.post(
            '/api/auth/register/',
            reg_payload,
            format='json',
            HTTP_X_BLOCKPAY_CLIENT_KEY=self.valid_client_key,
            HTTP_ORIGIN='http://localhost:3000',
        )
        self.assertEqual(res_reg.status_code, status.HTTP_201_CREATED)
        self.assertTrue(res_reg.data.get('success'))
        self.assertIn('token', res_reg.data)

        # Login with registered credentials
        login_payload = {
            'username': 'newbusiness',
            'password': 'SecurePassword456!',
        }
        res_login = self.client.post(
            '/api/auth/login/',
            login_payload,
            format='json',
            HTTP_X_BLOCKPAY_CLIENT_KEY=self.valid_client_key,
            HTTP_ORIGIN='http://localhost:3000',
        )
        self.assertEqual(res_login.status_code, status.HTTP_200_OK)
        self.assertIn('token', res_login.data)

    @patch('api.views.stellar_service.verify_ed25519_signature', return_value=True)
    def test_wallet_challenge_and_verification(self, mock_verify):
        # Request cryptographic challenge nonce
        req_res = self.client.post(
            '/api/auth/challenge/',
            {'public_key': self.wallet_biz},
            format='json',
            HTTP_X_BLOCKPAY_CLIENT_KEY=self.valid_client_key,
            HTTP_ORIGIN='http://localhost:3000',
        )
        self.assertEqual(req_res.status_code, status.HTTP_200_OK)
        nonce = req_res.data['nonce']

        # Verify wallet login
        verify_res = self.client.post(
            '/api/auth/wallet-verify/',
            {
                'public_key': self.wallet_biz,
                'nonce': nonce,
                'signature': 'MOCK_TESTNET_SIGNATURE',
            },
            format='json',
            HTTP_X_BLOCKPAY_CLIENT_KEY=self.valid_client_key,
            HTTP_ORIGIN='http://localhost:3000',
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertIn('token', verify_res.data)

    def test_recipient_crud_and_validation(self):
        # Create recipient
        payload = {
            'name': 'Alice Developer',
            'email': 'alice@stellar.org',
            'role_type': 'contractor',
            'stellar_address': self.wallet_rec1,
            'default_amount': '1500.0000000',
            'department': 'Core Engineering',
        }
        res = self.client.post(
            '/api/recipients/',
            payload,
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['name'], 'Alice Developer')

        # Check list
        list_res = self.client.get('/api/recipients/', **self._auth_headers())
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_res.data.get('results', list_res.data)), 1)

        # Invalid Stellar address should be rejected
        bad_res = self.client.post(
            '/api/recipients/',
            {
                'name': 'Bad Address',
                'stellar_address': 'invalid_not_stellar_key',
                'default_amount': '100.0',
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)

    # 2.0 Recurring Payroll Setup Tests
    def test_recurring_payroll_schedule_crud_and_cycles(self):
        # Create recipients
        rec1 = Recipient.objects.create(
            business=self.business,
            name="Alice Core",
            stellar_address=self.wallet_rec1,
            default_amount=Decimal('3000.0'),
        )
        rec2 = Recipient.objects.create(
            business=self.business,
            name="Bob Design",
            stellar_address=self.wallet_rec2,
            default_amount=Decimal('2000.0'),
        )

        today = datetime.date.today()
        schedule_payload = {
            'title': 'Bi-Weekly Core Engineering Payroll',
            'frequency': 'BI_WEEKLY',
            'start_date': today.isoformat(),
            'next_run_date': today.isoformat(),
            'memo_template': 'Bi-Weekly Retainer',
            'recipients_input': [
                {'recipient_id': rec1.id, 'amount': '3000.0000000'},
                {'recipient_id': rec2.id, 'amount': '2000.0000000'},
            ],
        }

        res = self.client.post(
            '/api/payroll-schedules/',
            schedule_payload,
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        sched_id = res.data['id']
        self.assertEqual(res.data['title'], 'Bi-Weekly Core Engineering Payroll')
        self.assertEqual(res.data['recipient_count'], 2)
        self.assertEqual(Decimal(str(res.data['total_amount'])), Decimal('5000.0'))
        self.assertTrue(len(res.data['upcoming_cycles']) >= 5)

        # Get upcoming cycles action
        cycles_res = self.client.get(
            f'/api/payroll-schedules/{sched_id}/upcoming-cycles/',
            **self._auth_headers(),
        )
        self.assertEqual(cycles_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(cycles_res.data['upcoming_cycles']), 5)

        # Pause and resume
        pause_res = self.client.post(
            f'/api/payroll-schedules/{sched_id}/pause/',
            **self._auth_headers(),
        )
        self.assertEqual(pause_res.status_code, status.HTTP_200_OK)
        self.assertFalse(pause_res.data['schedule']['is_active'])

        resume_res = self.client.post(
            f'/api/payroll-schedules/{sched_id}/resume/',
            **self._auth_headers(),
        )
        self.assertEqual(resume_res.status_code, status.HTTP_200_OK)
        self.assertTrue(resume_res.data['schedule']['is_active'])

    # 2.0 Payroll Batch Generation from Schedule Tests
    def test_payroll_batch_generation_from_schedule(self):
        rec = Recipient.objects.create(
            business=self.business,
            name="Charlie QA",
            stellar_address=self.wallet_rec1,
            default_amount=Decimal('1200.0'),
        )

        today = datetime.date.today()
        schedule = PayrollSchedule.objects.create(
            business=self.business,
            title="Monthly QA Payouts",
            frequency="MONTHLY",
            start_date=today,
            next_run_date=today,
            memo_template="Monthly QA Stipend",
        )
        PayrollScheduleRecipient.objects.create(
            schedule=schedule,
            recipient=rec,
            amount=Decimal('1200.0'),
        )

        # Generate batch from schedule
        gen_res = self.client.post(
            f'/api/payroll-schedules/{schedule.id}/generate-batch/',
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(gen_res.status_code, status.HTTP_201_CREATED)
        payroll_data = gen_res.data['payroll']
        self.assertEqual(payroll_data['status'], 'READY')
        self.assertEqual(Decimal(str(payroll_data['total_amount'])), Decimal('1200.0'))
        self.assertEqual(payroll_data['recipient_count'], 1)
        self.assertEqual(payroll_data['schedule'], schedule.id)

        # Verify next_run_date has been advanced to subsequent month
        schedule.refresh_from_db()
        self.assertGreater(schedule.next_run_date, today)

    # 2.0 Soroban Authorization & Duplicate Execution Protection Tests
    def test_soroban_authorization_and_duplicate_protection(self):
        rec = Recipient.objects.create(
            business=self.business,
            name="Diana Lead",
            stellar_address=self.wallet_rec1,
            default_amount=Decimal('4500.0'),
        )

        # Create draft payroll
        create_res = self.client.post(
            '/api/payroll-runs/',
            {
                'title': 'November Sprint 2',
                'memo': 'Lead payout',
                'recipients_input': [{'recipient_id': rec.id, 'amount': '4500.0000000'}],
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        payroll_id = create_res.data['id']
        self.assertEqual(create_res.data['status'], 'READY')

        fake_tx = "aa11bb22cc33dd44ee55ff667788990011223344556677889900aabbccddeeff"

        # 1. Attempt execution while unapproved -> MUST FAIL
        exec_fail = self.client.post(
            f'/api/payroll-runs/{payroll_id}/execute/',
            {
                'transaction_hash': fake_tx,
                'executed_by_wallet': self.wallet_biz,
                'soroban_batch_id': 101,
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(exec_fail.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('unapproved', exec_fail.data['error'].lower())

        # 2. Authorize and approve
        app_res = self.client.post(
            f'/api/payroll-runs/{payroll_id}/approve/',
            **self._auth_headers(),
        )
        self.assertEqual(app_res.status_code, status.HTTP_200_OK)
        self.assertEqual(app_res.data['payroll']['status'], 'APPROVED')
        self.assertEqual(app_res.data['payroll']['approved_by_username'], self.user.username)

        # 3. Execute approved batch
        exec_success = self.client.post(
            f'/api/payroll-runs/{payroll_id}/execute/',
            {
                'transaction_hash': fake_tx,
                'executed_by_wallet': self.wallet_biz,
                'soroban_batch_id': 101,
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(exec_success.status_code, status.HTTP_200_OK)
        self.assertEqual(exec_success.data['payroll']['status'], 'COMPLETED')

        # 4. Attempt duplicate execution of same batch -> MUST FAIL
        exec_dup = self.client.post(
            f'/api/payroll-runs/{payroll_id}/execute/',
            {
                'transaction_hash': "11223344556677889900aabbccddeeffaa11bb22cc33dd44ee55ff6677889900",
                'executed_by_wallet': self.wallet_biz,
                'soroban_batch_id': 102,
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(exec_dup.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('duplicate', exec_dup.data['error'].lower())

        # 5. Attempt execution of another batch with the SAME transaction hash -> MUST FAIL
        payroll_run_2 = PayrollRun.objects.create(
            business=self.business,
            title="Batch 2",
            status='APPROVED',
            total_amount=Decimal('500.0'),
            recipient_count=1,
        )
        PayrollItem.objects.create(
            payroll_run=payroll_run_2,
            recipient=rec,
            amount=Decimal('500.0'),
        )
        exec_dup_hash = self.client.post(
            f'/api/payroll-runs/{payroll_run_2.id}/execute/',
            {
                'transaction_hash': fake_tx,  # already recorded
                'executed_by_wallet': self.wallet_biz,
                'soroban_batch_id': 103,
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(exec_dup_hash.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('duplicate', exec_dup_hash.data['error'].lower())

    # 2.0 Partial Payment Reconciliation Tests
    def test_partial_payment_reconciliation_lifecycle(self):
        # Create an invoice for 1000 USDC
        inv_payload = {
            'recipient_name': 'Mobile App Agency',
            'recipient_wallet': self.wallet_rec1,
            'invoice_number': 'INV-2026-RECON-01',
            'description': 'Mobile wallet Flutter integration',
            'amount': '1000.0000000',
            'due_date': '2026-12-15',
        }
        res = self.client.post(
            '/api/invoices/',
            inv_payload,
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        inv_id = res.data['id']
        self.assertEqual(res.data['status'], 'PENDING')
        self.assertEqual(Decimal(str(res.data['remaining_balance'])), Decimal('1000.0'))
        self.assertEqual(Decimal(str(res.data['paid_amount'])), Decimal('0.0'))

        tx_part1 = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        tx_part2 = "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210"

        # 1. First partial payment: 400 USDC
        pay1_res = self.client.post(
            f'/api/invoices/{inv_id}/reconcile/',
            {
                'transaction_hash': tx_part1,
                'amount': '400.0000000',
                'payer_wallet': self.wallet_biz,
                'note': 'Initial 40% milestone',
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(pay1_res.status_code, status.HTTP_200_OK)
        inv_data_1 = pay1_res.data['invoice']
        self.assertEqual(inv_data_1['status'], 'PARTIALLY_PAID')
        self.assertEqual(Decimal(str(inv_data_1['paid_amount'])), Decimal('400.0'))
        self.assertEqual(Decimal(str(inv_data_1['remaining_balance'])), Decimal('600.0'))

        # Check payments endpoint
        payments_res = self.client.get(
            f'/api/invoices/{inv_id}/payments/',
            **self._auth_headers(),
        )
        self.assertEqual(payments_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(payments_res.data['payments']), 1)
        self.assertEqual(payments_res.data['payments'][0]['tx_hash'], tx_part1)

        # 2. Second partial payment: remaining 600 USDC
        pay2_res = self.client.post(
            f'/api/invoices/{inv_id}/reconcile/',
            {
                'transaction_hash': tx_part2,
                'amount': '600.0000000',
                'payer_wallet': self.wallet_biz,
                'note': 'Final 60% signoff settlement',
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(pay2_res.status_code, status.HTTP_200_OK)
        inv_data_2 = pay2_res.data['invoice']
        self.assertEqual(inv_data_2['status'], 'PAID')
        self.assertEqual(Decimal(str(inv_data_2['paid_amount'])), Decimal('1000.0'))
        self.assertEqual(Decimal(str(inv_data_2['remaining_balance'])), Decimal('0.0'))

        # Check payments endpoint has both transactions
        payments_final = self.client.get(
            f'/api/invoices/{inv_id}/payments/',
            **self._auth_headers(),
        )
        self.assertEqual(len(payments_final.data['payments']), 2)

    # 2.0 Over-crediting and Duplicate Reconciliation Protection Tests
    def test_reconciliation_overcrediting_and_duplicate_protection(self):
        invoice = Invoice.objects.create(
            business=self.business,
            recipient_name="Audit Firm",
            recipient_wallet=self.wallet_rec1,
            invoice_number="INV-OVERCREDIT-01",
            description="Smart contract security audit",
            amount=Decimal('800.0'),
            remaining_balance=Decimal('800.0'),
            status='PENDING',
        )

        tx_valid = "44556677889900aabbccddeeff0011223344556677889900aabbccddeeff0011"
        tx_overcredit = "77889900aabbccddeeff0011223344556677889900aabbccddeeff0011223344"

        # Reconcile partial 500 USDC
        self.client.post(
            f'/api/invoices/{invoice.id}/reconcile/',
            {'transaction_hash': tx_valid, 'amount': '500.0'},
            format='json',
            **self._auth_headers(),
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.remaining_balance, Decimal('300.0'))

        # 1. Over-crediting attempt: try to pay 400 when remaining is 300 -> MUST FAIL
        overcredit_res = self.client.post(
            f'/api/invoices/{invoice.id}/reconcile/',
            {'transaction_hash': tx_overcredit, 'amount': '400.0'},
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(overcredit_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('over-crediting', overcredit_res.data['error'].lower())

        # 2. Duplicate reconciliation attempt: try to reconcile tx_valid again -> MUST FAIL
        dup_recon = self.client.post(
            f'/api/invoices/{invoice.id}/reconcile/',
            {'transaction_hash': tx_valid, 'amount': '100.0'},
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(dup_recon.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('duplicate', dup_recon.data['error'].lower())

    # 2.0 Reconciliation Summary Statistics
    def test_reconciliation_summary_endpoint(self):
        # Create a paid invoice and a partially paid invoice
        inv1 = Invoice.objects.create(
            business=self.business,
            recipient_name="Vendor 1",
            recipient_wallet=self.wallet_rec1,
            invoice_number="INV-SUM-01",
            description="Hardware security keys",
            amount=Decimal('500.0'),
            remaining_balance=Decimal('500.0'),
        )
        self.client.post(
            f'/api/invoices/{inv1.id}/reconcile/',
            {'transaction_hash': "1234123412341234123412341234123412341234123412341234123412341234", 'amount': '500.0'},
            format='json',
            **self._auth_headers(),
        )

        inv2 = Invoice.objects.create(
            business=self.business,
            recipient_name="Vendor 2",
            recipient_wallet=self.wallet_rec2,
            invoice_number="INV-SUM-02",
            description="Cloud RPC nodes",
            amount=Decimal('1000.0'),
            remaining_balance=Decimal('1000.0'),
        )
        self.client.post(
            f'/api/invoices/{inv2.id}/reconcile/',
            {'transaction_hash': "5678567856785678567856785678567856785678567856785678567856785678", 'amount': '400.0'},
            format='json',
            **self._auth_headers(),
        )

        sum_res = self.client.get(
            '/api/invoices/reconciliation-summary/',
            **self._auth_headers(),
        )
        self.assertEqual(sum_res.status_code, status.HTTP_200_OK)
        data = sum_res.data['reconciliation_summary']
        self.assertEqual(Decimal(str(data['total_invoiced'])), Decimal('1500.0'))
        self.assertEqual(Decimal(str(data['total_collected'])), Decimal('900.0'))
        self.assertEqual(Decimal(str(data['total_outstanding'])), Decimal('600.0'))
        self.assertEqual(data['paid_invoices_count'], 1)
        self.assertEqual(data['partially_paid_invoices_count'], 1)

    # 2.0 Dashboard Summary Metrics Test
    def test_dashboard_summary_metrics_2_0(self):
        res = self.client.get('/api/dashboard/summary/', **self._auth_headers())
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        summary = res.data['summary']
        self.assertIn('total_usdc_paid', summary)
        self.assertIn('total_payroll_volume', summary)
        self.assertIn('total_invoice_collected', summary)
        self.assertIn('total_invoice_outstanding', summary)
        self.assertIn('active_schedules_count', summary)
        self.assertIn('partial_invoices_count', summary)

    def test_rate_limiting_headers(self):
        # Verify rate limiting headers are attached to API responses
        res = self.client.get('/api/dashboard/summary/', **self._auth_headers())
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('X-RateLimit-Limit', res.headers)
        self.assertIn('X-RateLimit-Remaining', res.headers)

    # 2.0 Additional Unit Test 1: Schedule Recipient Updating & Filtering
    def test_recurring_schedule_update_and_filtering(self):
        rec1 = Recipient.objects.create(
            business=self.business,
            name="Developer One",
            stellar_address=self.wallet_rec1,
            default_amount=Decimal('1000.0'),
        )
        rec2 = Recipient.objects.create(
            business=self.business,
            name="Developer Two",
            stellar_address=self.wallet_rec2,
            default_amount=Decimal('1500.0'),
        )

        today = datetime.date.today()
        # Create schedule
        create_res = self.client.post(
            '/api/payroll-schedules/',
            {
                'title': 'Engineering Retainers',
                'frequency': 'MONTHLY',
                'start_date': today.isoformat(),
                'next_run_date': today.isoformat(),
                'recipients_input': [{'recipient_id': rec1.id, 'amount': '1000.0'}],
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        sched_id = create_res.data['id']
        self.assertEqual(create_res.data['recipient_count'], 1)
        self.assertEqual(Decimal(str(create_res.data['total_amount'])), Decimal('1000.0'))

        # Update schedule with both recipients and change title
        patch_res = self.client.patch(
            f'/api/payroll-schedules/{sched_id}/',
            {
                'title': 'Updated Engineering Retainers',
                'recipients_input': [
                    {'recipient_id': rec1.id, 'amount': '1100.0'},
                    {'recipient_id': rec2.id, 'amount': '1900.0'},
                ],
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data['title'], 'Updated Engineering Retainers')
        self.assertEqual(patch_res.data['recipient_count'], 2)
        self.assertEqual(Decimal(str(patch_res.data['total_amount'])), Decimal('3000.0'))

        # Filter query tests
        list_monthly = self.client.get('/api/payroll-schedules/?frequency=MONTHLY', **self._auth_headers())
        self.assertEqual(list_monthly.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_monthly.data.get('results', list_monthly.data)), 1)

        list_weekly = self.client.get('/api/payroll-schedules/?frequency=WEEKLY', **self._auth_headers())
        self.assertEqual(list_weekly.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_weekly.data.get('results', list_weekly.data)), 0)

    # 2.0 Additional Unit Test 2: Payroll Run Item Modification Guards & Recipient Validation
    def test_payroll_run_item_modification_guards(self):
        rec = Recipient.objects.create(
            business=self.business,
            name="Security Specialist",
            stellar_address=self.wallet_rec1,
            default_amount=Decimal('800.0'),
        )

        # Create draft payroll run with no items initially
        run = PayrollRun.objects.create(
            business=self.business,
            title="Ad-hoc Bug Bounty Run",
            status='DRAFT',
            total_amount=Decimal('0.0'),
            recipient_count=0,
        )

        # 1. Invalid recipient ID -> 404
        bad_rec_res = self.client.post(
            f'/api/payroll-runs/{run.id}/add-item/',
            {'recipient_id': 99999, 'amount': '500.0'},
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(bad_rec_res.status_code, status.HTTP_404_NOT_FOUND)

        # 2. Invalid zero/negative amount -> 400
        bad_amt_res = self.client.post(
            f'/api/payroll-runs/{run.id}/add-item/',
            {'recipient_id': rec.id, 'amount': '-50.0'},
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(bad_amt_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Valid add-item
        add_res = self.client.post(
            f'/api/payroll-runs/{run.id}/add-item/',
            {'recipient_id': rec.id, 'amount': '800.0'},
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(add_res.status_code, status.HTTP_200_OK)
        item_id = add_res.data['item']['id']

        run.refresh_from_db()
        self.assertEqual(run.total_amount, Decimal('800.0'))
        self.assertEqual(run.recipient_count, 1)

        # 4. Approve batch
        app_res = self.client.post(
            f'/api/payroll-runs/{run.id}/approve/',
            **self._auth_headers(),
        )
        self.assertEqual(app_res.status_code, status.HTTP_200_OK)

        # 5. Guard: attempt to add or remove item from APPROVED batch -> MUST FAIL
        add_locked = self.client.post(
            f'/api/payroll-runs/{run.id}/add-item/',
            {'recipient_id': rec.id, 'amount': '200.0'},
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(add_locked.status_code, status.HTTP_400_BAD_REQUEST)

        remove_locked = self.client.post(
            f'/api/payroll-runs/{run.id}/remove-item/{item_id}/',
            **self._auth_headers(),
        )
        self.assertEqual(remove_locked.status_code, status.HTTP_400_BAD_REQUEST)

    # 2.0 Additional Unit Test 3: Invoice Full Settlement & Status Filtering
    def test_invoice_zero_balance_settlement_and_filtering(self):
        invoice = Invoice.objects.create(
            business=self.business,
            recipient_name="Design Contractor",
            recipient_wallet=self.wallet_rec1,
            invoice_number="INV-FULL-SETTLE-01",
            description="Complete product redesign",
            amount=Decimal('750.0'),
            remaining_balance=Decimal('750.0'),
            status='PENDING',
        )

        fake_tx = "9876543210fedcba9876543210fedcba9876543210fedcba9876543210fedcba"

        # 1. Full settlement without explicit amount (defaults to remaining balance)
        settle_res = self.client.post(
            f'/api/invoices/{invoice.id}/reconcile/',
            {
                'transaction_hash': fake_tx,
                'payer_wallet': self.wallet_biz,
                'note': 'Full single-transaction payment',
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(settle_res.status_code, status.HTTP_200_OK)
        inv_data = settle_res.data['invoice']
        self.assertEqual(inv_data['status'], 'PAID')
        self.assertEqual(Decimal(str(inv_data['paid_amount'])), Decimal('750.0'))
        self.assertEqual(Decimal(str(inv_data['remaining_balance'])), Decimal('0.0'))

        # 2. Attempt further settlement on paid invoice -> MUST FAIL
        post_settle = self.client.post(
            f'/api/invoices/{invoice.id}/reconcile/',
            {
                'transaction_hash': "1111222233334444555566667777888899990000aaaabbbbccccddddeeeeffff",
                'amount': '50.0',
            },
            format='json',
            **self._auth_headers(),
        )
        self.assertEqual(post_settle.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('already', post_settle.data['error'].lower())

        # 3. Status filter queries
        paid_res = self.client.get('/api/invoices/?status=PAID', **self._auth_headers())
        self.assertEqual(paid_res.status_code, status.HTTP_200_OK)
        self.assertTrue(len(paid_res.data.get('results', paid_res.data)) >= 1)

        pending_res = self.client.get('/api/invoices/?status=PENDING', **self._auth_headers())
        self.assertEqual(pending_res.status_code, status.HTTP_200_OK)
        for item in pending_res.data.get('results', pending_res.data):
            self.assertEqual(item['status'], 'PENDING')

    def test_root_url_redirects_to_api_docs(self):
        res = self.client.get('/')
        self.assertEqual(res.status_code, status.HTTP_302_FOUND)
        self.assertEqual(res.url, '/api/docs/')

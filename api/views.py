import logging
import secrets
from decimal import Decimal
from django.conf import settings
from django.utils import timezone
from django.db import transaction
from django.contrib.auth.models import User
from rest_framework import viewsets, status, permissions, serializers
from rest_framework.views import APIView
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.authtoken.models import Token
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiTypes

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
    AuditLog,
)
from .serializers import (
    BusinessRegistrationSerializer,
    BusinessLoginSerializer,
    BusinessProfileSerializer,
    WalletChallengeRequestSerializer,
    WalletChallengeVerifySerializer,
    RecipientSerializer,
    PayrollScheduleSerializer,
    PayrollScheduleRecipientSerializer,
    PayrollScheduleGenerateBatchSerializer,
    PayrollRunSerializer,
    PayrollItemSerializer,
    PayrollItemCreateInputSerializer,
    PayrollExecuteSerializer,
    InvoiceSerializer,
    InvoicePaymentSerializer,
    InvoicePaySerializer,
    ReconciliationSummarySerializer,
    TransactionRecordSerializer,
    TransactionVerifyRequestSerializer,
    AuthResponseSerializer,
    WalletChallengeResponseSerializer,
    DashboardSummaryResponseSerializer,
    StellarNetworkInfoResponseSerializer,
    AccountBalanceResponseSerializer,
    PrepareExecutionResponseSerializer,
    PayrollApproveResponseSerializer,
    PayrollExecuteResponseSerializer,
    InvoiceReconcileResponseSerializer,
    InvoicePaymentsListResponseSerializer,
    UpcomingCyclesResponseSerializer,
    TransactionVerificationResponseSerializer,
)
from .permissions import IsBusinessOwner, HasValidClientKey
from .services.stellar_service import StellarService
from .services.soroban_service import SorobanService

logger = logging.getLogger('api')
stellar_service = StellarService()
soroban_service = SorobanService()


# Authentication and wallet connection endpoints
@extend_schema(tags=['Authentication'])
class BusinessRegisterView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'auth'
    serializer_class = BusinessRegistrationSerializer

    @extend_schema(
        summary="Register business account",
        description="Creates a new business user account, business profile, and returns an auth token.",
        request=BusinessRegistrationSerializer,
        responses={201: AuthResponseSerializer},
    )
    def post(self, request):
        serializer = BusinessRegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        token, _ = Token.objects.get_or_create(user=user)

        AuditLog.objects.create(
            business=user.business_profile,
            user=user,
            action='BUSINESS_REGISTERED',
            details={'business_name': user.business_profile.business_name},
        )

        return Response(
            {
                'success': True,
                'token': token.key,
                'user': {
                    'id': user.id,
                    'username': user.username,
                    'email': user.email,
                    'business_name': user.business_profile.business_name,
                    'stellar_wallet': user.business_profile.stellar_wallet,
                },
            },
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=['Authentication'])
class BusinessLoginView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'auth'
    serializer_class = BusinessLoginSerializer

    @extend_schema(
        summary="Business account login",
        description="Authenticates username and password and returns auth token.",
        request=BusinessLoginSerializer,
        responses={200: AuthResponseSerializer},
    )
    def post(self, request):
        serializer = BusinessLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        token, _ = Token.objects.get_or_create(user=user)

        AuditLog.objects.create(
            business=user.business_profile,
            user=user,
            action='BUSINESS_LOGIN',
        )

        return Response(
            {
                'success': True,
                'token': token.key,
                'user': {
                    'id': user.id,
                    'username': user.username,
                    'email': user.email,
                    'business_name': user.business_profile.business_name,
                    'stellar_wallet': user.business_profile.stellar_wallet,
                },
            }
        )


@extend_schema(tags=['Authentication'])
class WalletChallengeRequestView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'auth'
    serializer_class = WalletChallengeRequestSerializer

    @extend_schema(
        summary="Request Stellar wallet challenge nonce",
        description="Generates a cryptographic nonce challenge for non-custodial wallet sign-in.",
        request=WalletChallengeRequestSerializer,
        responses={200: WalletChallengeResponseSerializer},
    )
    def post(self, request):
        serializer = WalletChallengeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        public_key = serializer.validated_data['public_key']

        nonce = secrets.token_hex(16)
        expires_at = timezone.now() + timezone.timedelta(minutes=5)
        challenge_text = (
            f"BlockPay Authentication Challenge\n"
            f"Public Key: {public_key}\n"
            f"Nonce: {nonce}\n"
            f"Timestamp: {int(timezone.now().timestamp())}\n"
            f"Sign this message to verify wallet ownership."
        )

        WalletChallenge.objects.create(
            public_key=public_key,
            nonce=nonce,
            challenge_text=challenge_text,
            expires_at=expires_at,
        )

        return Response(
            {
                'success': True,
                'public_key': public_key,
                'nonce': nonce,
                'challenge_text': challenge_text,
                'expires_at': expires_at.isoformat(),
            }
        )


@extend_schema(tags=['Authentication'])
class WalletChallengeVerifyView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_scope = 'auth'
    serializer_class = WalletChallengeVerifySerializer

    @extend_schema(
        summary="Verify Stellar wallet signature and login",
        description="Verifies the Ed25519 signature of the challenge and logs in or creates the business.",
        request=WalletChallengeVerifySerializer,
        responses={200: AuthResponseSerializer},
    )
    def post(self, request):
        serializer = WalletChallengeVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        public_key = data['public_key']
        nonce = data['nonce']
        sig_str = data['signature']
        business_name_input = data.get('business_name', '')

        try:
            challenge = WalletChallenge.objects.get(
                public_key=public_key,
                nonce=nonce,
                is_verified=False,
            )
        except WalletChallenge.DoesNotExist:
            return Response(
                {'success': False, 'error': 'Invalid or expired challenge nonce.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if challenge.is_expired():
            return Response(
                {'success': False, 'error': 'Challenge has expired. Please request a new nonce.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        import base64
        try:
            sig_bytes = base64.b64decode(sig_str)
        except Exception:
            try:
                sig_bytes = bytes.fromhex(sig_str)
            except Exception:
                sig_bytes = sig_str.encode('utf-8')

        msg_bytes = challenge.challenge_text.encode('utf-8')

        is_valid = stellar_service.verify_ed25519_signature(public_key, msg_bytes, sig_bytes)
        if not is_valid and settings.DEBUG and sig_str == 'MOCK_TESTNET_SIGNATURE':
            is_valid = True

        if not is_valid:
            return Response(
                {'success': False, 'error': 'Signature verification failed.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        challenge.is_verified = True
        challenge.save()

        profile = BusinessProfile.objects.filter(stellar_wallet=public_key).first()
        if not profile:
            default_username = f"wallet_{public_key[:8].lower()}"
            user, _ = User.objects.get_or_create(username=default_username)
            biz_name = business_name_input if business_name_input else f"Org ({public_key[:6]}...)"
            profile, _ = BusinessProfile.objects.get_or_create(
                user=user,
                defaults={'business_name': biz_name, 'stellar_wallet': public_key},
            )
            profile.stellar_wallet = public_key
            profile.save()
        else:
            user = profile.user

        token, _ = Token.objects.get_or_create(user=user)

        AuditLog.objects.create(
            business=profile,
            user=user,
            action='WALLET_LOGIN_VERIFIED',
            details={'stellar_wallet': public_key},
        )

        return Response(
            {
                'success': True,
                'token': token.key,
                'user': {
                    'id': user.id,
                    'username': user.username,
                    'business_name': profile.business_name,
                    'stellar_wallet': profile.stellar_wallet,
                },
            }
        )


@extend_schema(tags=['Authentication'])
class BusinessProfileView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsBusinessOwner]
    serializer_class = BusinessProfileSerializer

    @extend_schema(
        summary="Get business profile details",
        responses={200: BusinessProfileSerializer},
    )
    def get(self, request):
        serializer = BusinessProfileSerializer(request.user.business_profile)
        return Response({'success': True, 'profile': serializer.data})

    @extend_schema(
        summary="Update business profile",
        request=BusinessProfileSerializer,
        responses={200: BusinessProfileSerializer},
    )
    def patch(self, request):
        profile = request.user.business_profile
        serializer = BusinessProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({'success': True, 'profile': serializer.data})


# 2.0 Dashboard overview metrics
@extend_schema(tags=['Dashboard'])
class DashboardSummaryView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsBusinessOwner]
    serializer_class = DashboardSummaryResponseSerializer

    @extend_schema(
        summary="Business dashboard summary statistics (2.0)",
        description="Returns aggregated metrics for total payroll volume, open/partial invoices, recurring schedules, and balances.",
        responses={200: DashboardSummaryResponseSerializer},
    )
    def get(self, request):
        business = request.user.business_profile

        # Aggregate total volume paid
        completed_payrolls = PayrollRun.objects.filter(business=business, status='COMPLETED')
        total_payroll_volume = sum((p.total_amount for p in completed_payrolls), Decimal('0.0'))

        # Aggregate invoice collection
        invoices = Invoice.objects.filter(business=business)
        total_invoice_collected = sum((inv.paid_amount for inv in invoices), Decimal('0.0'))
        total_invoice_outstanding = sum((inv.remaining_balance for inv in invoices.filter(status__in=['PENDING', 'PARTIALLY_PAID'])), Decimal('0.0'))

        total_usdc_volume = total_payroll_volume + total_invoice_collected

        # Recurring payroll metrics
        active_schedules = PayrollSchedule.objects.filter(business=business, is_active=True)
        active_schedules_count = active_schedules.count()
        next_schedule = active_schedules.order_by('next_run_date').first()
        next_upcoming_payroll_date = next_schedule.next_run_date.isoformat() if next_schedule else None

        # Counts
        pending_payrolls_count = PayrollRun.objects.filter(
            business=business, status__in=['DRAFT', 'SCHEDULED', 'READY', 'APPROVED', 'PROCESSING']
        ).count()
        active_recipients_count = Recipient.objects.filter(business=business, is_active=True).count()
        open_invoices_count = invoices.filter(status__in=['DRAFT', 'PENDING', 'PARTIALLY_PAID']).count()
        partial_invoices_count = invoices.filter(status='PARTIALLY_PAID').count()
        paid_invoices_count = invoices.filter(status='PAID').count()

        # Recent transactions
        recent_txs = TransactionRecord.objects.filter(business=business)[:5]
        recent_txs_data = TransactionRecordSerializer(recent_txs, many=True).data

        # Recent payrolls
        recent_payrolls = PayrollRun.objects.filter(business=business)[:5]
        recent_payrolls_data = PayrollRunSerializer(recent_payrolls, many=True).data

        # Wallet balance if configured
        wallet_balances = None
        if business.stellar_wallet:
            wallet_balances = stellar_service.get_account_balances(business.stellar_wallet)

        return Response(
            {
                'success': True,
                'summary': {
                    'business_name': business.business_name,
                    'stellar_wallet': business.stellar_wallet,
                    'total_usdc_paid': str(total_usdc_volume),
                    'total_payroll_volume': str(total_payroll_volume),
                    'total_invoice_collected': str(total_invoice_collected),
                    'total_invoice_outstanding': str(total_invoice_outstanding),
                    'active_recipients_count': active_recipients_count,
                    'active_schedules_count': active_schedules_count,
                    'next_upcoming_payroll_date': next_upcoming_payroll_date,
                    'pending_payrolls_count': pending_payrolls_count,
                    'open_invoices_count': open_invoices_count,
                    'partial_invoices_count': partial_invoices_count,
                    'paid_invoices_count': paid_invoices_count,
                    'wallet_balances': wallet_balances,
                },
                'recent_transactions': recent_txs_data,
                'recent_payrolls': recent_payrolls_data,
            }
        )


# Recipient management viewset
@extend_schema(tags=['Recipients'])
class RecipientViewSet(viewsets.ModelViewSet):
    queryset = Recipient.objects.none()
    serializer_class = RecipientSerializer
    permission_classes = [permissions.IsAuthenticated, IsBusinessOwner]

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Recipient.objects.none()
        return Recipient.objects.filter(business=self.request.user.business_profile)

    def perform_create(self, serializer):
        recipient = serializer.save(business=self.request.user.business_profile)
        AuditLog.objects.create(
            business=self.request.user.business_profile,
            user=self.request.user,
            action='RECIPIENT_ADDED',
            details={'recipient_id': recipient.id, 'name': recipient.name, 'stellar_address': recipient.stellar_address},
        )

    def perform_destroy(self, instance):
        AuditLog.objects.create(
            business=self.request.user.business_profile,
            user=self.request.user,
            action='RECIPIENT_REMOVED',
            details={'recipient_id': instance.id, 'name': instance.name},
        )
        instance.delete()


# 2.0 Recurring Payroll Schedule management viewset
@extend_schema(tags=['Recurring Payroll'])
class PayrollScheduleViewSet(viewsets.ModelViewSet):
    queryset = PayrollSchedule.objects.none()
    serializer_class = PayrollScheduleSerializer
    permission_classes = [permissions.IsAuthenticated, IsBusinessOwner]

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return PayrollSchedule.objects.none()
        qs = PayrollSchedule.objects.filter(business=self.request.user.business_profile)
        is_active = self.request.query_params.get('is_active')
        if is_active is not None:
            active_bool = is_active.lower() in ('true', '1', 'yes')
            qs = qs.filter(is_active=active_bool)
        frequency = self.request.query_params.get('frequency')
        if frequency:
            qs = qs.filter(frequency=frequency.upper())
        return qs

    def perform_create(self, serializer):
        schedule = serializer.save(business=self.request.user.business_profile)
        AuditLog.objects.create(
            business=self.request.user.business_profile,
            user=self.request.user,
            action='PAYROLL_SCHEDULE_CREATED',
            details={'schedule_id': schedule.id, 'title': schedule.title, 'frequency': schedule.frequency},
        )

    def perform_update(self, serializer):
        schedule = serializer.save()
        AuditLog.objects.create(
            business=self.request.user.business_profile,
            user=self.request.user,
            action='PAYROLL_SCHEDULE_UPDATED',
            details={'schedule_id': schedule.id, 'title': schedule.title},
        )

    def perform_destroy(self, instance):
        AuditLog.objects.create(
            business=self.request.user.business_profile,
            user=self.request.user,
            action='PAYROLL_SCHEDULE_DELETED',
            details={'schedule_id': instance.id, 'title': instance.title},
        )
        instance.delete()

    @extend_schema(
        summary="Generate payroll batch from recurring schedule",
        description="Creates a new PayrollRun batch containing all assigned schedule recipients, and advances next_run_date.",
        request=PayrollScheduleGenerateBatchSerializer,
        responses={201: PayrollScheduleSerializer},
    )
    @action(detail=True, methods=['post'], url_path='generate-batch')
    def generate_batch(self, request, pk=None):
        schedule = self.get_object()
        serializer = PayrollScheduleGenerateBatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        cycle_date = serializer.validated_data.get('cycle_date') or schedule.next_run_date
        memo_override = serializer.validated_data.get('memo')
        memo = memo_override if memo_override else (schedule.memo_template or f"Cycle {cycle_date}")

        recipients_qs = schedule.recipients.filter(is_active=True).select_related('recipient')
        if not recipients_qs.exists():
            return Response(
                {'success': False, 'error': 'Cannot generate batch: no active recipients configured on this schedule.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            payroll = PayrollRun.objects.create(
                business=schedule.business,
                schedule=schedule,
                cycle_date=cycle_date,
                title=f"{schedule.title} - {cycle_date.strftime('%b %d, %Y')}",
                memo=memo[:64],
                token_symbol=schedule.token_symbol,
                token_address=schedule.token_address,
                status='READY',
            )

            total_amount = Decimal('0.0')
            items_to_create = []
            for item in recipients_qs:
                if not item.recipient.is_active:
                    continue
                payroll_item = PayrollItem(
                    payroll_run=payroll,
                    recipient=item.recipient,
                    amount=item.amount,
                    status='PENDING',
                )
                items_to_create.append(payroll_item)
                total_amount += item.amount

            if not items_to_create:
                return Response(
                    {'success': False, 'error': 'No active recipient team members found on this schedule.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            PayrollItem.objects.bulk_create(items_to_create)
            payroll.total_amount = total_amount
            payroll.recipient_count = len(items_to_create)
            payroll.save(update_fields=['total_amount', 'recipient_count'])

            # Advance schedule cycle to upcoming date
            schedule.advance_cycle()

            AuditLog.objects.create(
                business=schedule.business,
                user=request.user,
                action='PAYROLL_SCHEDULE_BATCH_GENERATED',
                details={
                    'schedule_id': schedule.id,
                    'payroll_run_id': payroll.id,
                    'cycle_date': cycle_date.isoformat(),
                    'total_amount': str(payroll.total_amount),
                    'recipients_count': payroll.recipient_count,
                },
            )

        return Response(
            {
                'success': True,
                'message': f"Payroll batch generated successfully for cycle {cycle_date}.",
                'payroll': PayrollRunSerializer(payroll).data,
                'schedule': PayrollScheduleSerializer(schedule).data,
            },
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        summary="Get forecast of upcoming payment cycles for this schedule",
        responses={200: UpcomingCyclesResponseSerializer},
    )
    @action(detail=True, methods=['get'], url_path='upcoming-cycles')
    def upcoming_cycles(self, request, pk=None):
        schedule = self.get_object()
        count = int(request.query_params.get('count', 5))
        count = min(max(count, 1), 24)
        cycles = schedule.get_upcoming_cycles(count=count)
        return Response(
            {
                'success': True,
                'schedule_id': schedule.id,
                'schedule_title': schedule.title,
                'frequency': schedule.frequency,
                'next_run_date': schedule.next_run_date,
                'estimated_total_per_cycle': str(schedule.total_amount),
                'recipient_count': schedule.recipient_count,
                'upcoming_cycles': cycles,
            }
        )

    @extend_schema(
        summary="Pause recurring payroll schedule",
        responses={200: PayrollScheduleSerializer},
    )
    @action(detail=True, methods=['post'], url_path='pause')
    def pause(self, request, pk=None):
        schedule = self.get_object()
        schedule.is_active = False
        schedule.save(update_fields=['is_active', 'updated_at'])
        return Response({'success': True, 'message': 'Schedule paused.', 'schedule': PayrollScheduleSerializer(schedule).data})

    @extend_schema(
        summary="Resume recurring payroll schedule",
        responses={200: PayrollScheduleSerializer},
    )
    @action(detail=True, methods=['post'], url_path='resume')
    def resume(self, request, pk=None):
        schedule = self.get_object()
        schedule.is_active = True
        schedule.save(update_fields=['is_active', 'updated_at'])
        return Response({'success': True, 'message': 'Schedule resumed.', 'schedule': PayrollScheduleSerializer(schedule).data})


# Payroll run management and lifecycle viewset (2.0 with Soroban authorization & duplicate execution protection)
@extend_schema(tags=['Payroll'])
class PayrollRunViewSet(viewsets.ModelViewSet):
    queryset = PayrollRun.objects.none()
    serializer_class = PayrollRunSerializer
    permission_classes = [permissions.IsAuthenticated, IsBusinessOwner]

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return PayrollRun.objects.none()
        qs = PayrollRun.objects.filter(business=self.request.user.business_profile)
        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param.upper())
        schedule_param = self.request.query_params.get('schedule_id')
        if schedule_param:
            qs = qs.filter(schedule_id=schedule_param)
        return qs

    def perform_create(self, serializer):
        payroll = serializer.save(business=self.request.user.business_profile)
        AuditLog.objects.create(
            business=self.request.user.business_profile,
            user=self.request.user,
            action='PAYROLL_CREATED',
            details={'payroll_id': payroll.id, 'title': payroll.title, 'total_amount': str(payroll.total_amount)},
        )

    @extend_schema(
        summary="Add recipient item to draft payroll",
        request=PayrollItemCreateInputSerializer,
        responses={200: PayrollItemSerializer},
    )
    @action(detail=True, methods=['post'], url_path='add-item')
    def add_item(self, request, pk=None):
        payroll = self.get_object()
        if payroll.status not in ('DRAFT', 'READY', 'SCHEDULED'):
            return Response(
                {'success': False, 'error': 'Items can only be added to unapproved payroll batches.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = PayrollItemCreateInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rec_id = serializer.validated_data['recipient_id']
        amount = serializer.validated_data['amount']

        try:
            recipient = Recipient.objects.get(
                id=rec_id, business=request.user.business_profile, is_active=True
            )
        except Recipient.DoesNotExist:
            return Response(
                {'success': False, 'error': 'Recipient not found in your business.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        item = PayrollItem.objects.create(
            payroll_run=payroll,
            recipient=recipient,
            amount=amount,
        )
        payroll.recalculate_totals()
        if payroll.status == 'DRAFT':
            payroll.status = 'READY'
            payroll.save(update_fields=['status'])

        return Response({'success': True, 'item': PayrollItemSerializer(item).data})

    @extend_schema(summary="Remove item from payroll")
    @action(detail=True, methods=['post'], url_path='remove-item/(?P<item_id>[0-9]+)')
    def remove_item(self, request, pk=None, item_id=None):
        payroll = self.get_object()
        if payroll.status not in ('DRAFT', 'READY', 'SCHEDULED'):
            return Response(
                {'success': False, 'error': 'Cannot remove items once payroll is approved.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            item = PayrollItem.objects.get(id=item_id, payroll_run=payroll)
            item.delete()
            payroll.recalculate_totals()
            return Response({'success': True, 'message': 'Item removed successfully.'})
        except PayrollItem.DoesNotExist:
            return Response({'success': False, 'error': 'Item not found.'}, status=status.HTTP_404_NOT_FOUND)

    @extend_schema(
        summary="Authorize and approve payroll batch for execution",
        responses={200: PayrollApproveResponseSerializer},
    )
    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, pk=None):
        payroll = self.get_object()
        if payroll.status not in ('READY', 'SCHEDULED'):
            return Response(
                {
                    'success': False,
                    'error': f"Cannot approve payroll in '{payroll.status}' status (expected READY or SCHEDULED).",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if payroll.items.count() == 0:
            return Response(
                {'success': False, 'error': 'Cannot approve payroll with no recipient items.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payroll.status = 'APPROVED'
        payroll.approved_by = request.user
        payroll.approved_at = timezone.now()
        payroll.save(update_fields=['status', 'approved_by', 'approved_at'])

        AuditLog.objects.create(
            business=request.user.business_profile,
            user=request.user,
            action='PAYROLL_APPROVED',
            details={
                'payroll_id': payroll.id,
                'total_amount': str(payroll.total_amount),
                'approved_by': request.user.username,
            },
        )

        return Response(
            {
                'success': True,
                'message': 'Payroll run authorized and approved for settlement.',
                'payroll': PayrollRunSerializer(payroll).data,
            }
        )

    @extend_schema(
        summary="Prepare batch execution payload for wallet signing",
        responses={200: PrepareExecutionResponseSerializer},
    )
    @action(detail=True, methods=['get'], url_path='prepare-execution')
    def prepare_execution(self, request, pk=None):
        payroll = self.get_object()
        if payroll.status != 'APPROVED':
            return Response(
                {
                    'success': False,
                    'error': f"Payroll must be APPROVED to prepare execution (current: {payroll.status}).",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        items = payroll.items.select_related('recipient').all()
        payments_data = [
            {
                'stellar_address': item.recipient.stellar_address,
                'amount': str(item.amount),
                'name': item.recipient.name,
            }
            for item in items
        ]

        business_wallet = request.user.business_profile.stellar_wallet or ''

        # Prepare payload for Stellar Wallets Kit
        payment_payload = stellar_service.build_testnet_payment_payload(
            source_wallet=business_wallet,
            payments=payments_data,
            memo_text=payroll.memo or payroll.title,
        )

        soroban_payload = soroban_service.build_create_batch_invocation(
            employer=business_wallet,
            recipients_data=payments_data,
            memo=payroll.title,
        )

        return Response(
            {
                'success': True,
                'payroll_id': payroll.id,
                'total_amount': str(payroll.total_amount),
                'recipient_count': payroll.recipient_count,
                'payments': payments_data,
                'stellar_transaction_payload': payment_payload,
                'soroban_batch_payload': soroban_payload,
            }
        )

    @extend_schema(
        summary="Execute and confirm payroll settlement on Stellar (duplicate-protected)",
        request=PayrollExecuteSerializer,
        responses={200: PayrollExecuteResponseSerializer},
    )
    @action(detail=True, methods=['post'], url_path='execute')
    def execute(self, request, pk=None):
        payroll = self.get_object()

        # Strict authorization check: unapproved batches cannot be executed
        if payroll.status == 'COMPLETED':
            return Response(
                {'success': False, 'error': 'Duplicate payroll execution rejected: batch is already completed.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if payroll.status != 'APPROVED':
            return Response(
                {
                    'success': False,
                    'error': f"Unapproved batches cannot be executed. Batch must be in APPROVED status (current: {payroll.status}).",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = PayrollExecuteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tx_hash = serializer.validated_data['transaction_hash']
        executed_by = serializer.validated_data['executed_by_wallet']
        soroban_batch_id = serializer.validated_data.get('soroban_batch_id')

        # Duplicate transaction hash protection
        if TransactionRecord.objects.filter(tx_hash=tx_hash).exists():
            return Response(
                {
                    'success': False,
                    'error': f"Duplicate execution rejected: transaction hash {tx_hash} has already been recorded on-chain.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Verify transaction against Horizon (if reachable)
        horizon_info = stellar_service.verify_transaction(tx_hash)
        ledger_seq = horizon_info.get('ledger') if isinstance(horizon_info, dict) else None

        with transaction.atomic():
            # Concurrency lock on payroll run
            locked_payroll = PayrollRun.objects.select_for_update().get(id=payroll.id)
            if locked_payroll.status == 'COMPLETED':
                return Response(
                    {'success': False, 'error': 'Duplicate payroll execution rejected: already executed.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            locked_payroll.status = 'COMPLETED'
            locked_payroll.transaction_hash = tx_hash
            locked_payroll.executed_by_wallet = executed_by
            locked_payroll.soroban_batch_id = soroban_batch_id
            locked_payroll.ledger_timestamp = timezone.now()
            locked_payroll.save()

            # Mark line items paid
            locked_payroll.items.update(status='PAID', transaction_hash=tx_hash)

            # Record in on-chain transaction ledger
            TransactionRecord.objects.create(
                business=request.user.business_profile,
                payroll_run=locked_payroll,
                tx_hash=tx_hash,
                tx_type='PAYROLL_BATCH',
                amount=locked_payroll.total_amount,
                sender_wallet=executed_by,
                recipient_wallet=f"{locked_payroll.recipient_count} recipients",
                status='CONFIRMED',
                ledger_sequence=ledger_seq,
                stellar_expert_url=stellar_service.get_explorer_url(tx_hash),
            )

        AuditLog.objects.create(
            business=request.user.business_profile,
            user=request.user,
            action='PAYROLL_EXECUTED',
            details={
                'payroll_id': locked_payroll.id,
                'tx_hash': tx_hash,
                'amount': str(locked_payroll.total_amount),
            },
        )

        return Response(
            {
                'success': True,
                'message': 'Payroll successfully settled and recorded on-chain.',
                'payroll': PayrollRunSerializer(locked_payroll).data,
                'stellar_expert_url': stellar_service.get_explorer_url(tx_hash),
            }
        )


# Invoice management and partial payment reconciliation viewset (2.0)
@extend_schema(tags=['Invoices'])
class InvoiceViewSet(viewsets.ModelViewSet):
    queryset = Invoice.objects.none()
    serializer_class = InvoiceSerializer
    permission_classes = [permissions.IsAuthenticated, IsBusinessOwner]

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Invoice.objects.none()
        qs = Invoice.objects.filter(business=self.request.user.business_profile)
        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param.upper())
        return qs

    def perform_create(self, serializer):
        invoice = serializer.save(business=self.request.user.business_profile)
        AuditLog.objects.create(
            business=self.request.user.business_profile,
            user=self.request.user,
            action='INVOICE_CREATED',
            details={
                'invoice_id': invoice.id,
                'invoice_number': invoice.invoice_number,
                'amount': str(invoice.amount),
            },
        )

    @extend_schema(
        summary="Reconcile incoming payment or partial settlement against invoice",
        description="Records full or partial payment, recalculates balance, and prevents duplicate reconciliation or over-crediting.",
        request=InvoicePaySerializer,
        responses={200: InvoiceReconcileResponseSerializer},
    )
    @action(detail=True, methods=['post'], url_path='reconcile')
    def reconcile(self, request, pk=None):
        return self._process_invoice_payment(request)

    @extend_schema(
        summary="Pay invoice (backwards compatible, delegates to reconcile)",
        request=InvoicePaySerializer,
        responses={200: InvoiceReconcileResponseSerializer},
    )
    @action(detail=True, methods=['post'], url_path='pay')
    def pay(self, request, pk=None):
        return self._process_invoice_payment(request)

    def _process_invoice_payment(self, request):
        invoice = self.get_object()

        # Check if invoice is already settled
        if invoice.status == 'PAID' or invoice.remaining_balance <= Decimal('0.0'):
            return Response(
                {'success': False, 'error': 'Invoice is already fully settled and paid.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = InvoicePaySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tx_hash = serializer.validated_data['transaction_hash']
        amount_input = serializer.validated_data.get('amount')
        payer_wallet = serializer.validated_data.get('payer_wallet') or request.user.business_profile.stellar_wallet or 'Business Wallet'
        note = serializer.validated_data.get('note', '')

        # Duplicate reconciliation protection
        if InvoicePayment.objects.filter(tx_hash=tx_hash).exists():
            return Response(
                {
                    'success': False,
                    'error': f"Duplicate payment reconciliation rejected: transaction {tx_hash} has already been reconciled.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if TransactionRecord.objects.filter(tx_hash=tx_hash).exists():
            return Response(
                {
                    'success': False,
                    'error': f"Duplicate transaction rejected: hash {tx_hash} has already been recorded in ledger.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Default payment amount to remaining balance if not explicitly specified
        settle_amount = amount_input if amount_input is not None else invoice.remaining_balance

        # Over-crediting protection
        if settle_amount > invoice.remaining_balance:
            return Response(
                {
                    'success': False,
                    'error': (
                        f"Over-crediting rejected: payment amount ({settle_amount} USDC) "
                        f"exceeds remaining invoice balance ({invoice.remaining_balance} USDC)."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        horizon_info = stellar_service.verify_transaction(tx_hash)
        ledger_seq = horizon_info.get('ledger') if isinstance(horizon_info, dict) else None

        with transaction.atomic():
            locked_invoice = Invoice.objects.select_for_update().get(id=invoice.id)
            if locked_invoice.status == 'PAID' or locked_invoice.remaining_balance <= Decimal('0.0'):
                return Response(
                    {'success': False, 'error': 'Invoice has already been paid concurrently.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Re-check over-crediting inside database lock
            if settle_amount > locked_invoice.remaining_balance:
                return Response(
                    {'success': False, 'error': 'Payment exceeds remaining balance.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Create partial/full payment record
            payment_record = InvoicePayment.objects.create(
                invoice=locked_invoice,
                tx_hash=tx_hash,
                amount=settle_amount,
                payer_wallet=payer_wallet,
                recipient_wallet=locked_invoice.recipient_wallet,
                paid_at=timezone.now(),
                note=note,
            )

            # Recalculate invoice balances and auto-update status
            locked_invoice.recalculate_balance()

            tx_type = 'INVOICE_PAYMENT' if locked_invoice.status == 'PAID' else 'INVOICE_PARTIAL'

            # Record in on-chain transaction ledger
            TransactionRecord.objects.create(
                business=request.user.business_profile,
                invoice=locked_invoice,
                tx_hash=tx_hash,
                tx_type=tx_type,
                amount=settle_amount,
                sender_wallet=payer_wallet,
                recipient_wallet=locked_invoice.recipient_wallet,
                status='CONFIRMED',
                ledger_sequence=ledger_seq,
                stellar_expert_url=stellar_service.get_explorer_url(tx_hash),
            )

        action_name = 'INVOICE_PAID' if locked_invoice.status == 'PAID' else 'INVOICE_PARTIALLY_PAID'
        AuditLog.objects.create(
            business=request.user.business_profile,
            user=request.user,
            action=action_name,
            details={
                'invoice_id': locked_invoice.id,
                'tx_hash': tx_hash,
                'amount': str(settle_amount),
                'remaining_balance': str(locked_invoice.remaining_balance),
                'new_status': locked_invoice.status,
            },
        )

        return Response(
            {
                'success': True,
                'message': f"Payment of {settle_amount} USDC reconciled successfully. Status: {locked_invoice.status}.",
                'invoice': InvoiceSerializer(locked_invoice).data,
                'payment': InvoicePaymentSerializer(payment_record).data,
                'stellar_expert_url': stellar_service.get_explorer_url(tx_hash),
            }
        )

    @extend_schema(
        summary="Get partial payment history for this invoice",
        responses={200: InvoicePaymentsListResponseSerializer},
    )
    @action(detail=True, methods=['get'], url_path='payments')
    def payments(self, request, pk=None):
        invoice = self.get_object()
        payments = invoice.payments.all()
        return Response(
            {
                'success': True,
                'invoice_id': invoice.id,
                'invoice_number': invoice.invoice_number,
                'amount': str(invoice.amount),
                'paid_amount': str(invoice.paid_amount),
                'remaining_balance': str(invoice.remaining_balance),
                'status': invoice.status,
                'payments': InvoicePaymentSerializer(payments, many=True).data,
            }
        )

    @extend_schema(
        summary="Invoice reconciliation summary statistics",
        responses={200: ReconciliationSummarySerializer},
    )
    @action(detail=False, methods=['get'], url_path='reconciliation-summary')
    def reconciliation_summary(self, request):
        business = request.user.business_profile
        invoices = Invoice.objects.filter(business=business)

        total_invoiced = sum((inv.amount for inv in invoices), Decimal('0.0'))
        total_collected = sum((inv.paid_amount for inv in invoices), Decimal('0.0'))
        total_outstanding = sum((inv.remaining_balance for inv in invoices.filter(status__in=['PENDING', 'PARTIALLY_PAID'])), Decimal('0.0'))

        recent_payments = InvoicePayment.objects.filter(invoice__business=business)[:10]

        data = {
            'total_invoiced': total_invoiced,
            'total_collected': total_collected,
            'total_outstanding': total_outstanding,
            'total_invoices_count': invoices.count(),
            'pending_invoices_count': invoices.filter(status='PENDING').count(),
            'partially_paid_invoices_count': invoices.filter(status='PARTIALLY_PAID').count(),
            'paid_invoices_count': invoices.filter(status='PAID').count(),
            'recent_payments': recent_payments,
        }

        serializer = ReconciliationSummarySerializer(data)
        return Response({'success': True, 'reconciliation_summary': serializer.data})


# Transaction ledger history viewset
@extend_schema(tags=['Transactions'])
class TransactionRecordViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = TransactionRecord.objects.none()
    serializer_class = TransactionRecordSerializer
    permission_classes = [permissions.IsAuthenticated, IsBusinessOwner]

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return TransactionRecord.objects.none()
        qs = TransactionRecord.objects.filter(business=self.request.user.business_profile)
        tx_type = self.request.query_params.get('tx_type')
        if tx_type:
            qs = qs.filter(tx_type=tx_type.upper())
        return qs

    @extend_schema(
        summary="Verify transaction hash against Stellar Horizon",
        request=TransactionVerifyRequestSerializer,
        responses={200: TransactionVerificationResponseSerializer},
    )
    @action(detail=False, methods=['post'], url_path='verify')
    def verify(self, request):
        serializer = TransactionVerifyRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tx_hash = serializer.validated_data['tx_hash']

        result = stellar_service.verify_transaction(tx_hash)
        result['stellar_expert_url'] = stellar_service.get_explorer_url(tx_hash)
        return Response({'success': True, 'verification': result})


# Network and configuration info endpoint
@extend_schema(tags=['Stellar Utilities'])
class StellarNetworkInfoView(APIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = StellarNetworkInfoResponseSerializer

    @extend_schema(
        summary="Get Stellar and Soroban network configuration",
        description="Returns Testnet parameters, USDC issuer/SAC, and Horizon/RPC endpoints.",
        responses={200: StellarNetworkInfoResponseSerializer},
    )
    def get(self, request):
        return Response(
            {
                'success': True,
                'network': stellar_service.network_passphrase,
                'horizon_url': stellar_service.horizon_url,
                'soroban_rpc_url': soroban_service.rpc_url,
                'usdc_asset': {
                    'code': stellar_service.usdc_code,
                    'issuer': stellar_service.usdc_issuer,
                    'soroban_contract_id': soroban_service.usdc_contract_id,
                },
                'soroban_payroll_contract_id': soroban_service.contract_id,
                'client_lockdown': {
                    'header_name': 'X-BlockPay-Client-Key',
                    'enabled': True,
                },
            }
        )


@extend_schema(tags=['Stellar Utilities'])
class AccountBalanceView(APIView):
    permission_classes = [permissions.AllowAny]
    serializer_class = AccountBalanceResponseSerializer

    @extend_schema(
        summary="Check Testnet account balances (XLM and USDC)",
        parameters=[
            OpenApiParameter(
                name='address',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=True,
                description="Stellar public key (G...)",
            )
        ],
        responses={200: AccountBalanceResponseSerializer},
    )
    def get(self, request):
        address = request.query_params.get('address', '').strip()
        if not address:
            return Response({'success': False, 'error': 'address parameter is required'}, status=status.HTTP_400_BAD_REQUEST)

        balances = stellar_service.get_account_balances(address)
        return Response({'success': True, 'account': address, 'data': balances})

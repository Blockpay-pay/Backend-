from decimal import Decimal
from django.contrib.auth.models import User
from django.contrib.auth import authenticate
from django.db import transaction
from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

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
from .utils import (
    sanitize_text,
    validate_stellar_public_key,
    validate_tx_hash,
)


# Business registration serializer
class BusinessRegistrationSerializer(serializers.ModelSerializer):
    business_name = serializers.CharField(max_length=255, required=True)
    stellar_wallet = serializers.CharField(max_length=56, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ['username', 'email', 'password', 'business_name', 'stellar_wallet']

    def validate_business_name(self, value):
        cleaned = sanitize_text(value, max_length=255)
        if not cleaned:
            raise serializers.ValidationError("Business name cannot be empty.")
        return cleaned

    def validate_stellar_wallet(self, value):
        if value:
            value = value.strip()
            if not validate_stellar_public_key(value):
                raise serializers.ValidationError("Invalid Stellar public key format (expected G... 56 chars).")
        return value

    def create(self, validated_data):
        business_name = validated_data.pop('business_name')
        stellar_wallet = validated_data.pop('stellar_wallet', '')
        password = validated_data.pop('password')

        user = User.objects.create_user(
            username=validated_data['username'],
            email=validated_data.get('email', ''),
            password=password,
        )

        BusinessProfile.objects.create(
            user=user,
            business_name=business_name,
            stellar_wallet=stellar_wallet,
            contact_email=user.email,
        )
        return user


# Business login serializer
class BusinessLoginSerializer(serializers.Serializer):
    username = serializers.CharField(required=True)
    password = serializers.CharField(write_only=True, required=True)

    def validate(self, attrs):
        user = authenticate(username=attrs['username'], password=attrs['password'])
        if not user:
            raise serializers.ValidationError("Invalid username or password.")
        if not hasattr(user, 'business_profile'):
            raise serializers.ValidationError("No business profile associated with this account.")
        attrs['user'] = user
        return attrs


# Stellar wallet non-custodial challenge request serializer
class WalletChallengeRequestSerializer(serializers.Serializer):
    public_key = serializers.CharField(max_length=56, required=True)

    def validate_public_key(self, value):
        val = value.strip()
        if not validate_stellar_public_key(val):
            raise serializers.ValidationError("Invalid Stellar public key format.")
        return val


# Stellar wallet signature verification serializer
class WalletChallengeVerifySerializer(serializers.Serializer):
    public_key = serializers.CharField(max_length=56, required=True)
    nonce = serializers.CharField(max_length=64, required=True)
    signature = serializers.CharField(required=True)
    business_name = serializers.CharField(max_length=255, required=False, default='')

    def validate_public_key(self, value):
        val = value.strip()
        if not validate_stellar_public_key(val):
            raise serializers.ValidationError("Invalid Stellar public key.")
        return val


# Business profile detail serializer
class BusinessProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True)
    email = serializers.CharField(source='user.email', read_only=True)

    class Meta:
        model = BusinessProfile
        fields = [
            'id',
            'username',
            'email',
            'business_name',
            'stellar_wallet',
            'contact_email',
            'created_at',
            'updated_at',
        ]

    def validate_stellar_wallet(self, value):
        if value:
            val = value.strip()
            if not validate_stellar_public_key(val):
                raise serializers.ValidationError("Invalid Stellar address.")
            return val
        return value


# Team member and recipient serializer
class RecipientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Recipient
        fields = [
            'id',
            'name',
            'email',
            'role_type',
            'stellar_address',
            'default_amount',
            'department',
            'is_active',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate_name(self, value):
        cleaned = sanitize_text(value, max_length=255)
        if not cleaned:
            raise serializers.ValidationError("Recipient name is required.")
        return cleaned

    def validate_department(self, value):
        return sanitize_text(value, max_length=128) if value else ''

    def validate_stellar_address(self, value):
        val = value.strip()
        if not validate_stellar_public_key(val):
            raise serializers.ValidationError(
                "Invalid Stellar public key. Must start with 'G' and be 56 characters."
            )
        return val

    def validate_default_amount(self, value):
        if value < Decimal('0.0'):
            raise serializers.ValidationError("Default amount cannot be negative.")
        return value


# 2.0 Recurring Payroll Schedule Recipient Serializer
class PayrollScheduleRecipientSerializer(serializers.ModelSerializer):
    recipient_name = serializers.CharField(source='recipient.name', read_only=True)
    recipient_address = serializers.CharField(source='recipient.stellar_address', read_only=True)
    recipient_role = serializers.CharField(source='recipient.role_type', read_only=True)

    class Meta:
        model = PayrollScheduleRecipient
        fields = [
            'id',
            'recipient',
            'recipient_name',
            'recipient_address',
            'recipient_role',
            'amount',
            'is_active',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate_amount(self, value):
        if value <= Decimal('0.0'):
            raise serializers.ValidationError("Assigned amount must be strictly greater than zero.")
        return value


# 2.0 Input for assigning recipient to recurring payroll schedule
class PayrollScheduleRecipientInputSerializer(serializers.Serializer):
    recipient_id = serializers.IntegerField(required=True)
    amount = serializers.DecimalField(max_digits=18, decimal_places=7, required=False)

    def validate_amount(self, value):
        if value is not None and value <= Decimal('0.0'):
            raise serializers.ValidationError("Amount must be greater than zero.")
        return value


# 2.0 Recurring Payroll Schedule Serializer
class PayrollScheduleSerializer(serializers.ModelSerializer):
    recipients = PayrollScheduleRecipientSerializer(many=True, read_only=True)
    recipients_input = PayrollScheduleRecipientInputSerializer(many=True, write_only=True, required=False)
    total_amount = serializers.DecimalField(max_digits=20, decimal_places=7, read_only=True)
    recipient_count = serializers.IntegerField(read_only=True)
    upcoming_cycles = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = PayrollSchedule
        fields = [
            'id',
            'title',
            'frequency',
            'start_date',
            'next_run_date',
            'end_date',
            'token_symbol',
            'token_address',
            'memo_template',
            'is_active',
            'auto_generate_batches',
            'last_run_at',
            'total_amount',
            'recipient_count',
            'recipients',
            'recipients_input',
            'upcoming_cycles',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'total_amount',
            'recipient_count',
            'last_run_at',
            'upcoming_cycles',
            'created_at',
            'updated_at',
        ]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_upcoming_cycles(self, obj):
        return obj.get_upcoming_cycles(count=5)

    def validate_title(self, value):
        cleaned = sanitize_text(value, max_length=255)
        if not cleaned:
            raise serializers.ValidationError("Schedule title cannot be empty.")
        return cleaned

    def validate_memo_template(self, value):
        return sanitize_text(value, max_length=64) if value else ''

    def create(self, validated_data):
        recipients_input = validated_data.pop('recipients_input', [])
        business = validated_data.pop('business', None)
        if not business and 'request' in self.context:
            business = self.context['request'].user.business_profile

        with transaction.atomic():
            schedule = PayrollSchedule.objects.create(business=business, **validated_data)

            for item in recipients_input:
                r_id = item['recipient_id']
                try:
                    rec = Recipient.objects.get(id=r_id, business=business, is_active=True)
                except Recipient.DoesNotExist:
                    raise serializers.ValidationError(f"Active recipient with ID {r_id} not found in business.")

                amt = item.get('amount')
                if amt is None or amt <= Decimal('0.0'):
                    amt = rec.default_amount
                if amt <= Decimal('0.0'):
                    raise serializers.ValidationError(f"Recipient {rec.name} has no valid payment amount specified.")

                PayrollScheduleRecipient.objects.create(
                    schedule=schedule,
                    recipient=rec,
                    amount=amt,
                )

            return schedule

    def update(self, instance, validated_data):
        recipients_input = validated_data.pop('recipients_input', None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        if recipients_input is not None:
            business = instance.business
            with transaction.atomic():
                instance.recipients.all().delete()
                for item in recipients_input:
                    r_id = item['recipient_id']
                    try:
                        rec = Recipient.objects.get(id=r_id, business=business, is_active=True)
                    except Recipient.DoesNotExist:
                        raise serializers.ValidationError(f"Recipient ID {r_id} not found in business.")
                    amt = item.get('amount')
                    if amt is None or amt <= Decimal('0.0'):
                        amt = rec.default_amount
                    if amt <= Decimal('0.0'):
                        raise serializers.ValidationError(f"Recipient {rec.name} requires positive payment amount.")
                    PayrollScheduleRecipient.objects.create(
                        schedule=instance,
                        recipient=rec,
                        amount=amt,
                    )

        return instance


# 2.0 Trigger batch generation from schedule
class PayrollScheduleGenerateBatchSerializer(serializers.Serializer):
    cycle_date = serializers.DateField(required=False)
    memo = serializers.CharField(max_length=64, required=False, allow_blank=True)


# Payroll item serializer
class PayrollItemSerializer(serializers.ModelSerializer):
    recipient_name = serializers.CharField(source='recipient.name', read_only=True)
    recipient_address = serializers.CharField(source='recipient.stellar_address', read_only=True)
    recipient_role = serializers.CharField(source='recipient.role_type', read_only=True)

    class Meta:
        model = PayrollItem
        fields = [
            'id',
            'recipient',
            'recipient_name',
            'recipient_address',
            'recipient_role',
            'amount',
            'status',
            'transaction_hash',
            'created_at',
        ]
        read_only_fields = ['id', 'status', 'transaction_hash', 'created_at']

    def validate_amount(self, value):
        if value <= Decimal('0.0'):
            raise serializers.ValidationError("Payment amount must be strictly greater than zero.")
        return value


# Payroll item input payload serializer
class PayrollItemCreateInputSerializer(serializers.Serializer):
    recipient_id = serializers.IntegerField(required=True)
    amount = serializers.DecimalField(max_digits=18, decimal_places=7, required=True)

    def validate_amount(self, value):
        if value <= Decimal('0.0'):
            raise serializers.ValidationError("Amount must be greater than zero.")
        return value


# Payroll run creation and detail serializer (2.0 with schedule and approval metadata)
class PayrollRunSerializer(serializers.ModelSerializer):
    items = PayrollItemSerializer(many=True, read_only=True)
    recipients_input = PayrollItemCreateInputSerializer(many=True, write_only=True, required=False)
    schedule_title = serializers.CharField(source='schedule.title', read_only=True)
    approved_by_username = serializers.CharField(source='approved_by.username', read_only=True)

    class Meta:
        model = PayrollRun
        fields = [
            'id',
            'schedule',
            'schedule_title',
            'cycle_date',
            'title',
            'memo',
            'token_symbol',
            'token_address',
            'status',
            'total_amount',
            'recipient_count',
            'soroban_batch_id',
            'transaction_hash',
            'executed_by_wallet',
            'approved_by',
            'approved_by_username',
            'approved_at',
            'ledger_timestamp',
            'items',
            'recipients_input',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'schedule_title',
            'status',
            'total_amount',
            'recipient_count',
            'soroban_batch_id',
            'transaction_hash',
            'executed_by_wallet',
            'approved_by',
            'approved_by_username',
            'approved_at',
            'ledger_timestamp',
            'created_at',
            'updated_at',
        ]

    def validate_title(self, value):
        cleaned = sanitize_text(value, max_length=255)
        if not cleaned:
            raise serializers.ValidationError("Payroll title cannot be empty.")
        return cleaned

    def validate_memo(self, value):
        return sanitize_text(value, max_length=64) if value else ''

    def create(self, validated_data):
        items_data = validated_data.pop('recipients_input', [])
        business = validated_data.pop('business', None)
        if not business and 'request' in self.context:
            business = self.context['request'].user.business_profile

        with transaction.atomic():
            payroll = PayrollRun.objects.create(business=business, **validated_data)

            total = Decimal('0.0')
            created_items = []
            for item_info in items_data:
                recipient_id = item_info['recipient_id']
                amount = item_info['amount']
                try:
                    recipient = Recipient.objects.get(id=recipient_id, business=business, is_active=True)
                except Recipient.DoesNotExist:
                    raise serializers.ValidationError(
                        f"Recipient with ID {recipient_id} not found in your organization."
                    )

                item = PayrollItem.objects.create(
                    payroll_run=payroll,
                    recipient=recipient,
                    amount=amount,
                )
                created_items.append(item)
                total += amount

            payroll.total_amount = total
            payroll.recipient_count = len(created_items)
            if created_items:
                payroll.status = 'READY'
            payroll.save()

            return payroll


# Payroll execution request serializer
class PayrollExecuteSerializer(serializers.Serializer):
    transaction_hash = serializers.CharField(max_length=64, required=True)
    soroban_batch_id = serializers.IntegerField(required=False, allow_null=True)
    executed_by_wallet = serializers.CharField(max_length=56, required=True)

    def validate_transaction_hash(self, value):
        val = value.strip()
        if not validate_tx_hash(val):
            raise serializers.ValidationError("Transaction hash must be a 64-character hexadecimal string.")
        return val

    def validate_executed_by_wallet(self, value):
        val = value.strip()
        if not validate_stellar_public_key(val):
            raise serializers.ValidationError("Invalid Stellar public key for executing wallet.")
        return val


# 2.0 Partial invoice payment record serializer
class InvoicePaymentSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source='invoice.invoice_number', read_only=True)
    stellar_expert_url = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = InvoicePayment
        fields = [
            'id',
            'invoice',
            'invoice_number',
            'tx_hash',
            'amount',
            'payer_wallet',
            'recipient_wallet',
            'paid_at',
            'note',
            'stellar_expert_url',
            'created_at',
        ]
        read_only_fields = ['id', 'invoice_number', 'stellar_expert_url', 'paid_at', 'created_at']

    @extend_schema_field(serializers.CharField())
    def get_stellar_expert_url(self, obj):
        return f"https://stellar.expert/explorer/testnet/tx/{obj.tx_hash}"

    def validate_amount(self, value):
        if value <= Decimal('0.0'):
            raise serializers.ValidationError("Payment amount must be greater than zero.")
        return value

    def validate_tx_hash(self, value):
        val = value.strip()
        if not validate_tx_hash(val):
            raise serializers.ValidationError("Transaction hash must be a 64-character hexadecimal hash.")
        return val


# Invoice serializer (2.0 with balance and payment history)
class InvoiceSerializer(serializers.ModelSerializer):
    recipient_details = RecipientSerializer(source='recipient', read_only=True)
    payments = InvoicePaymentSerializer(many=True, read_only=True)

    class Meta:
        model = Invoice
        fields = [
            'id',
            'recipient',
            'recipient_details',
            'recipient_name',
            'recipient_wallet',
            'invoice_number',
            'description',
            'amount',
            'paid_amount',
            'remaining_balance',
            'due_date',
            'status',
            'transaction_hash',
            'paid_at',
            'payments',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'paid_amount',
            'remaining_balance',
            'status',
            'transaction_hash',
            'paid_at',
            'payments',
            'created_at',
            'updated_at',
        ]

    def validate_recipient_wallet(self, value):
        val = value.strip()
        if not validate_stellar_public_key(val):
            raise serializers.ValidationError("Invalid recipient Stellar wallet.")
        return val

    def validate_invoice_number(self, value):
        return sanitize_text(value, max_length=64)

    def validate_description(self, value):
        return sanitize_text(value, max_length=1000)

    def validate_amount(self, value):
        if value <= Decimal('0.0'):
            raise serializers.ValidationError("Invoice amount must be greater than zero.")
        return value

    def create(self, validated_data):
        business = validated_data.pop('business', None)
        if not business and 'request' in self.context:
            business = self.context['request'].user.business_profile
        amt = validated_data.get('amount', Decimal('0.0'))
        validated_data['remaining_balance'] = amt
        validated_data['paid_amount'] = Decimal('0.0')
        return Invoice.objects.create(business=business, **validated_data)


# 2.0 Invoice payment / reconciliation input serializer
class InvoicePaySerializer(serializers.Serializer):
    transaction_hash = serializers.CharField(max_length=64, required=True)
    amount = serializers.DecimalField(max_digits=18, decimal_places=7, required=False)
    payer_wallet = serializers.CharField(max_length=56, required=False, allow_blank=True)
    note = serializers.CharField(max_length=255, required=False, allow_blank=True)

    def validate_transaction_hash(self, value):
        val = value.strip()
        if not validate_tx_hash(val):
            raise serializers.ValidationError("Transaction hash must be a 64-character hex string.")
        return val

    def validate_amount(self, value):
        if value is not None and value <= Decimal('0.0'):
            raise serializers.ValidationError("Payment amount must be greater than zero.")
        return value

    def validate_payer_wallet(self, value):
        if value:
            val = value.strip()
            if not validate_stellar_public_key(val):
                raise serializers.ValidationError("Invalid payer Stellar wallet address.")
            return val
        return value


# 2.0 Reconciliation Summary Serializer
class ReconciliationSummarySerializer(serializers.Serializer):
    total_invoiced = serializers.DecimalField(max_digits=20, decimal_places=7)
    total_collected = serializers.DecimalField(max_digits=20, decimal_places=7)
    total_outstanding = serializers.DecimalField(max_digits=20, decimal_places=7)
    total_invoices_count = serializers.IntegerField()
    pending_invoices_count = serializers.IntegerField()
    partially_paid_invoices_count = serializers.IntegerField()
    paid_invoices_count = serializers.IntegerField()
    recent_payments = InvoicePaymentSerializer(many=True)


# Transaction ledger record serializer
class TransactionRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = TransactionRecord
        fields = [
            'id',
            'payroll_run',
            'invoice',
            'tx_hash',
            'tx_type',
            'amount',
            'sender_wallet',
            'recipient_wallet',
            'status',
            'ledger_sequence',
            'ledger_closed_at',
            'stellar_expert_url',
            'created_at',
        ]
        read_only_fields = fields


# Transaction verification request serializer
class TransactionVerifyRequestSerializer(serializers.Serializer):
    tx_hash = serializers.CharField(max_length=64, required=True)

    def validate_tx_hash(self, value):
        val = value.strip()
        if not validate_tx_hash(val):
            raise serializers.ValidationError("Must be a 64-character hexadecimal hash.")
        return val


# -------------------------------------------------------------
# OpenAPI / Swagger Typed Response Schemas
# -------------------------------------------------------------

class AuthUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    email = serializers.EmailField()
    business_name = serializers.CharField()
    stellar_wallet = serializers.CharField(allow_null=True)


class AuthResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    token = serializers.CharField()
    user = AuthUserSerializer()


class WalletChallengeResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    public_key = serializers.CharField()
    nonce = serializers.CharField()
    challenge_text = serializers.CharField()
    expires_at = serializers.DateTimeField()


class DashboardSummaryDataSerializer(serializers.Serializer):
    business_name = serializers.CharField()
    stellar_wallet = serializers.CharField(allow_null=True)
    total_usdc_paid = serializers.CharField()
    total_payroll_volume = serializers.CharField()
    total_invoice_collected = serializers.CharField()
    total_invoice_outstanding = serializers.CharField()
    active_recipients_count = serializers.IntegerField()
    active_schedules_count = serializers.IntegerField()
    next_upcoming_payroll_date = serializers.CharField(allow_null=True)
    pending_payrolls_count = serializers.IntegerField()
    open_invoices_count = serializers.IntegerField()
    partial_invoices_count = serializers.IntegerField()
    paid_invoices_count = serializers.IntegerField()
    wallet_balances = serializers.DictField(required=False, allow_null=True)


class DashboardSummaryResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    summary = DashboardSummaryDataSerializer()
    recent_transactions = TransactionRecordSerializer(many=True)
    recent_payrolls = serializers.ListField(child=serializers.DictField())


class StellarNetworkInfoResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    network = serializers.CharField()
    horizon_url = serializers.CharField()
    soroban_rpc_url = serializers.CharField()
    usdc_asset = serializers.DictField()
    soroban_payroll_contract_id = serializers.CharField()
    client_lockdown = serializers.DictField()


class AccountBalanceResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    account = serializers.CharField()
    data = serializers.DictField()


class PrepareExecutionResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    payroll_id = serializers.IntegerField()
    total_amount = serializers.CharField()
    recipient_count = serializers.IntegerField()
    payments = serializers.ListField(child=serializers.DictField())
    stellar_transaction_payload = serializers.DictField()
    soroban_batch_payload = serializers.DictField()


class PayrollApproveResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    message = serializers.CharField()
    payroll = serializers.DictField()


class PayrollExecuteResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    message = serializers.CharField()
    payroll = serializers.DictField()
    stellar_expert_url = serializers.CharField()


class InvoiceReconcileResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    message = serializers.CharField()
    invoice = InvoiceSerializer()
    payment = InvoicePaymentSerializer()
    stellar_expert_url = serializers.CharField()


class InvoicePaymentsListResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    invoice_id = serializers.IntegerField()
    invoice_number = serializers.CharField()
    amount = serializers.CharField()
    paid_amount = serializers.CharField()
    remaining_balance = serializers.CharField()
    status = serializers.CharField()
    payments = InvoicePaymentSerializer(many=True)


class UpcomingCyclesResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    schedule_id = serializers.IntegerField()
    schedule_title = serializers.CharField()
    frequency = serializers.CharField()
    next_run_date = serializers.DateField()
    estimated_total_per_cycle = serializers.CharField()
    recipient_count = serializers.IntegerField()
    upcoming_cycles = serializers.ListField(child=serializers.CharField())


class TransactionVerificationResultSerializer(serializers.Serializer):
    confirmed = serializers.BooleanField()
    ledger = serializers.IntegerField(required=False, allow_null=True)
    created_at = serializers.CharField(required=False, allow_null=True)
    fee_charged = serializers.CharField(required=False, allow_null=True)
    source_account = serializers.CharField(required=False, allow_null=True)
    stellar_expert_url = serializers.CharField()
    error = serializers.CharField(required=False, allow_null=True)


class TransactionVerificationResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField(default=True)
    verification = TransactionVerificationResultSerializer()


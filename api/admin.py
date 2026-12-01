from django.contrib import admin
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


@admin.register(BusinessProfile)
class BusinessProfileAdmin(admin.ModelAdmin):
    list_display = ('business_name', 'stellar_wallet', 'user', 'contact_email', 'created_at')
    search_fields = ('business_name', 'stellar_wallet', 'user__username', 'contact_email')


@admin.register(Recipient)
class RecipientAdmin(admin.ModelAdmin):
    list_display = ('name', 'role_type', 'stellar_address', 'default_amount', 'business', 'is_active')
    list_filter = ('role_type', 'is_active')
    search_fields = ('name', 'stellar_address', 'email')


class PayrollScheduleRecipientInline(admin.TabularInline):
    model = PayrollScheduleRecipient
    extra = 0


@admin.register(PayrollSchedule)
class PayrollScheduleAdmin(admin.ModelAdmin):
    list_display = ('title', 'frequency', 'next_run_date', 'is_active', 'business', 'created_at')
    list_filter = ('frequency', 'is_active')
    search_fields = ('title', 'business__business_name')
    inlines = [PayrollScheduleRecipientInline]


class PayrollItemInline(admin.TabularInline):
    model = PayrollItem
    extra = 0


@admin.register(PayrollRun)
class PayrollRunAdmin(admin.ModelAdmin):
    list_display = ('title', 'status', 'total_amount', 'token_symbol', 'recipient_count', 'schedule', 'approved_by', 'transaction_hash', 'business')
    list_filter = ('status', 'token_symbol')
    search_fields = ('title', 'transaction_hash', 'business__business_name')
    inlines = [PayrollItemInline]


class InvoicePaymentInline(admin.TabularInline):
    model = InvoicePayment
    extra = 0


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ('invoice_number', 'recipient_name', 'amount', 'paid_amount', 'remaining_balance', 'status', 'due_date', 'business')
    list_filter = ('status',)
    search_fields = ('invoice_number', 'recipient_name', 'recipient_wallet', 'transaction_hash')
    inlines = [InvoicePaymentInline]


@admin.register(InvoicePayment)
class InvoicePaymentAdmin(admin.ModelAdmin):
    list_display = ('invoice', 'amount', 'payer_wallet', 'tx_hash', 'paid_at')
    search_fields = ('tx_hash', 'invoice__invoice_number', 'payer_wallet')


@admin.register(TransactionRecord)
class TransactionRecordAdmin(admin.ModelAdmin):
    list_display = ('tx_hash', 'tx_type', 'amount', 'status', 'sender_wallet', 'recipient_wallet', 'created_at')
    list_filter = ('tx_type', 'status')
    search_fields = ('tx_hash', 'sender_wallet', 'recipient_wallet')


@admin.register(WalletChallenge)
class WalletChallengeAdmin(admin.ModelAdmin):
    list_display = ('public_key', 'nonce', 'expires_at', 'is_verified', 'created_at')
    list_filter = ('is_verified',)
    search_fields = ('public_key', 'nonce')


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('action', 'business', 'user', 'ip_address', 'created_at')
    list_filter = ('action',)
    search_fields = ('action', 'user__username', 'business__business_name')

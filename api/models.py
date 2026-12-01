from decimal import Decimal
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from .utils import compute_next_cycle_date, generate_upcoming_cycles


# Business entity linked to authenticated Django user
class BusinessProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='business_profile')
    business_name = models.CharField(max_length=255)
    stellar_wallet = models.CharField(max_length=56, blank=True, null=True, db_index=True)
    contact_email = models.EmailField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.business_name} ({self.stellar_wallet or 'No wallet'})"


# Team members, contractors, and freelancers receiving payments
class Recipient(models.Model):
    ROLE_CHOICES = [
        ('employee', 'Employee'),
        ('contractor', 'Contractor'),
        ('freelancer', 'Freelancer'),
    ]

    business = models.ForeignKey(BusinessProfile, on_delete=models.CASCADE, related_name='recipients')
    name = models.CharField(max_length=255)
    email = models.EmailField(blank=True, null=True)
    role_type = models.CharField(max_length=32, choices=ROLE_CHOICES, default='employee')
    stellar_address = models.CharField(max_length=56, db_index=True)
    default_amount = models.DecimalField(max_digits=18, decimal_places=7, default=Decimal('0.0'))
    department = models.CharField(max_length=128, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} - {self.role_type} ({self.stellar_address[:6]}...{self.stellar_address[-4:]})"


# 2.0 Recurring payroll schedule container
class PayrollSchedule(models.Model):
    FREQUENCY_CHOICES = [
        ('WEEKLY', 'Weekly'),
        ('BI_WEEKLY', 'Bi-Weekly'),
        ('SEMI_MONTHLY', 'Semi-Monthly'),
        ('MONTHLY', 'Monthly'),
    ]

    business = models.ForeignKey(BusinessProfile, on_delete=models.CASCADE, related_name='payroll_schedules')
    title = models.CharField(max_length=255)
    frequency = models.CharField(max_length=32, choices=FREQUENCY_CHOICES, default='MONTHLY')
    start_date = models.DateField(default=timezone.now)
    next_run_date = models.DateField(default=timezone.now)
    end_date = models.DateField(null=True, blank=True)
    token_symbol = models.CharField(max_length=12, default='USDC')
    token_address = models.CharField(max_length=56, blank=True)
    memo_template = models.CharField(max_length=64, blank=True)
    is_active = models.BooleanField(default=True)
    auto_generate_batches = models.BooleanField(default=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.title} [{self.frequency}] - Next: {self.next_run_date} ({'Active' if self.is_active else 'Paused'})"

    @property
    def total_amount(self) -> Decimal:
        return sum((item.amount for item in self.recipients.filter(is_active=True)), Decimal('0.0'))

    @property
    def recipient_count(self) -> int:
        return self.recipients.filter(is_active=True).count()

    def calculate_next_date(self, current_date=None):
        base = current_date or self.next_run_date
        return compute_next_cycle_date(base, self.frequency)

    def advance_cycle(self):
        self.last_run_at = timezone.now()
        self.next_run_date = self.calculate_next_date(self.next_run_date)
        self.save(update_fields=['last_run_at', 'next_run_date', 'updated_at'])

    def get_upcoming_cycles(self, count: int = 5):
        return generate_upcoming_cycles(self.next_run_date, self.frequency, count=count)


# 2.0 Recipient assignment to recurring payroll schedule
class PayrollScheduleRecipient(models.Model):
    schedule = models.ForeignKey(PayrollSchedule, on_delete=models.CASCADE, related_name='recipients')
    recipient = models.ForeignKey(Recipient, on_delete=models.CASCADE, related_name='scheduled_payrolls')
    amount = models.DecimalField(max_digits=18, decimal_places=7)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('schedule', 'recipient')
        ordering = ['recipient__name']

    def __str__(self):
        return f"{self.recipient.name} on {self.schedule.title}: {self.amount} {self.schedule.token_symbol}"


# Payroll batch run container (scaled to 2.0 with schedule linkage and approval tracking)
class PayrollRun(models.Model):
    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('SCHEDULED', 'Scheduled'),
        ('READY', 'Ready'),
        ('APPROVED', 'Approved'),
        ('PROCESSING', 'Processing'),
        ('COMPLETED', 'Completed'),
        ('FAILED', 'Failed'),
        ('CANCELLED', 'Cancelled'),
    ]

    business = models.ForeignKey(BusinessProfile, on_delete=models.CASCADE, related_name='payroll_runs')
    schedule = models.ForeignKey(
        PayrollSchedule, null=True, blank=True, on_delete=models.SET_NULL, related_name='payroll_runs'
    )
    cycle_date = models.DateField(null=True, blank=True)
    title = models.CharField(max_length=255)
    memo = models.CharField(max_length=64, blank=True)
    token_symbol = models.CharField(max_length=12, default='USDC')
    token_address = models.CharField(max_length=56, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    total_amount = models.DecimalField(max_digits=20, decimal_places=7, default=Decimal('0.0'))
    recipient_count = models.PositiveIntegerField(default=0)
    soroban_batch_id = models.BigIntegerField(null=True, blank=True)
    transaction_hash = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    executed_by_wallet = models.CharField(max_length=56, blank=True, null=True)
    approved_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='approved_payroll_runs'
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    ledger_timestamp = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.title} [{self.status}] - {self.total_amount} {self.token_symbol}"

    def recalculate_totals(self):
        # Recalculate total amount and recipient count from line items
        items = self.items.all()
        self.recipient_count = items.count()
        self.total_amount = sum((item.amount for item in items), Decimal('0.0'))
        self.save(update_fields=['recipient_count', 'total_amount'])


# Individual payout line item inside a payroll run
class PayrollItem(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('PROCESSING', 'Processing'),
        ('PAID', 'Paid'),
        ('FAILED', 'Failed'),
    ]

    payroll_run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name='items')
    recipient = models.ForeignKey(Recipient, on_delete=models.PROTECT, related_name='payroll_items')
    amount = models.DecimalField(max_digits=18, decimal_places=7)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    transaction_hash = models.CharField(max_length=64, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.recipient.name} - {self.amount} USDC"


# Business invoice for contractors and clients (2.0 with partial settlement tracking)
class Invoice(models.Model):
    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('PENDING', 'Pending'),
        ('PARTIALLY_PAID', 'Partially Paid'),
        ('PAID', 'Paid'),
        ('CANCELLED', 'Cancelled'),
    ]

    business = models.ForeignKey(BusinessProfile, on_delete=models.CASCADE, related_name='invoices')
    recipient = models.ForeignKey(Recipient, on_delete=models.SET_NULL, null=True, blank=True, related_name='invoices')
    recipient_name = models.CharField(max_length=255)
    recipient_wallet = models.CharField(max_length=56)
    invoice_number = models.CharField(max_length=64, db_index=True)
    description = models.TextField()
    amount = models.DecimalField(max_digits=18, decimal_places=7)
    paid_amount = models.DecimalField(max_digits=18, decimal_places=7, default=Decimal('0.0'))
    remaining_balance = models.DecimalField(max_digits=18, decimal_places=7, default=Decimal('0.0'))
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    transaction_hash = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Invoice {self.invoice_number} - {self.paid_amount}/{self.amount} USDC [{self.status}]"

    def save(self, *args, **kwargs):
        # Default remaining_balance to full amount if newly created and unpaid
        if self._state.adding and self.remaining_balance == Decimal('0.0') and self.paid_amount == Decimal('0.0'):
            self.remaining_balance = self.amount
        super().save(*args, **kwargs)

    def recalculate_balance(self):
        # Calculate aggregate settlements from InvoicePayment records
        payments = self.payments.all()
        total_paid = sum((p.amount for p in payments), Decimal('0.0'))
        self.paid_amount = total_paid
        remaining = self.amount - total_paid
        self.remaining_balance = max(Decimal('0.0'), remaining)

        if self.remaining_balance == Decimal('0.0') and total_paid > Decimal('0.0'):
            self.status = 'PAID'
            latest_payment = payments.order_by('-paid_at').first()
            if latest_payment:
                self.paid_at = latest_payment.paid_at
                self.transaction_hash = latest_payment.tx_hash
        elif total_paid > Decimal('0.0'):
            self.status = 'PARTIALLY_PAID'
        elif self.status not in ('DRAFT', 'CANCELLED'):
            self.status = 'PENDING'

        self.save(update_fields=['paid_amount', 'remaining_balance', 'status', 'paid_at', 'transaction_hash', 'updated_at'])


# 2.0 Individual payment settlement against an invoice (partial reconciliation)
class InvoicePayment(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='payments')
    tx_hash = models.CharField(max_length=64, unique=True, db_index=True)
    amount = models.DecimalField(max_digits=18, decimal_places=7)
    payer_wallet = models.CharField(max_length=56)
    recipient_wallet = models.CharField(max_length=56, blank=True)
    paid_at = models.DateTimeField(default=timezone.now)
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-paid_at']

    def __str__(self):
        return f"Payment of {self.amount} USDC for {self.invoice.invoice_number} (tx: {self.tx_hash[:8]}...)"


# On-chain transaction ledger entry for auditing and reconciliation
class TransactionRecord(models.Model):
    TYPE_CHOICES = [
        ('PAYROLL_BATCH', 'Payroll Batch'),
        ('PAYROLL_SINGLE', 'Direct Payroll'),
        ('INVOICE_PAYMENT', 'Invoice Payment'),
        ('INVOICE_PARTIAL', 'Invoice Partial Payment'),
    ]

    STATUS_CHOICES = [
        ('SUBMITTED', 'Submitted'),
        ('CONFIRMED', 'Confirmed'),
        ('FAILED', 'Failed'),
    ]

    business = models.ForeignKey(BusinessProfile, on_delete=models.CASCADE, related_name='transactions')
    payroll_run = models.ForeignKey(PayrollRun, on_delete=models.SET_NULL, null=True, blank=True, related_name='transactions')
    invoice = models.ForeignKey(Invoice, on_delete=models.SET_NULL, null=True, blank=True, related_name='transactions')
    tx_hash = models.CharField(max_length=64, db_index=True)
    tx_type = models.CharField(max_length=30, choices=TYPE_CHOICES)
    amount = models.DecimalField(max_digits=20, decimal_places=7)
    sender_wallet = models.CharField(max_length=56)
    recipient_wallet = models.CharField(max_length=128, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='CONFIRMED')
    ledger_sequence = models.BigIntegerField(null=True, blank=True)
    ledger_closed_at = models.DateTimeField(null=True, blank=True)
    stellar_expert_url = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.tx_type} - {self.tx_hash[:8]}... ({self.amount} USDC)"


# Non-custodial wallet cryptographic login challenge
class WalletChallenge(models.Model):
    public_key = models.CharField(max_length=56, db_index=True)
    nonce = models.CharField(max_length=64, unique=True)
    challenge_text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    is_verified = models.BooleanField(default=False)

    def is_expired(self):
        return timezone.now() > self.expires_at

    def __str__(self):
        return f"Challenge {self.public_key[:6]}... ({'verified' if self.is_verified else 'pending'})"


# Audit trail for sensitive business operations
class AuditLog(models.Model):
    business = models.ForeignKey(BusinessProfile, on_delete=models.CASCADE, null=True, blank=True)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=100)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.created_at}] {self.action} by {self.user or 'System'}"

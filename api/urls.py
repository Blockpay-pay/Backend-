from django.urls import path, include
from rest_framework.routers import DefaultRouter
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

from .views import (
    BusinessRegisterView,
    BusinessLoginView,
    BusinessProfileView,
    WalletChallengeRequestView,
    WalletChallengeVerifyView,
    DashboardSummaryView,
    RecipientViewSet,
    PayrollScheduleViewSet,
    PayrollRunViewSet,
    InvoiceViewSet,
    TransactionRecordViewSet,
    StellarNetworkInfoView,
    AccountBalanceView,
)

router = DefaultRouter()
router.register(r'recipients', RecipientViewSet, basename='recipient')
router.register(r'payroll-schedules', PayrollScheduleViewSet, basename='payroll-schedule')
router.register(r'payroll-runs', PayrollRunViewSet, basename='payroll-run')
router.register(r'invoices', InvoiceViewSet, basename='invoice')
router.register(r'transactions', TransactionRecordViewSet, basename='transaction')

urlpatterns = [
    # Authentication endpoints
    path('auth/register/', BusinessRegisterView.as_view(), name='auth-register'),
    path('auth/login/', BusinessLoginView.as_view(), name='auth-login'),
    path('auth/profile/', BusinessProfileView.as_view(), name='auth-profile'),
    path('auth/challenge/', WalletChallengeRequestView.as_view(), name='auth-challenge'),
    path('auth/wallet-verify/', WalletChallengeVerifyView.as_view(), name='auth-wallet-verify'),

    # Business dashboard summary
    path('dashboard/summary/', DashboardSummaryView.as_view(), name='dashboard-summary'),

    # Stellar network utilities
    path('network/info/', StellarNetworkInfoView.as_view(), name='network-info'),
    path('network/balance/', AccountBalanceView.as_view(), name='network-balance'),

    # OpenAPI schema and interactive documentation
    path('schema/', SpectacularAPIView.as_view(), name='schema'),
    path('docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),

    # Viewsets routes
    path('', include(router.urls)),
]

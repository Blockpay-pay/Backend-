from rest_framework import permissions
from django.conf import settings


# Ensure request includes valid X-BlockPay-Client-Key
class HasValidClientKey(permissions.BasePermission):
    def has_permission(self, request, view):
        expected_key = getattr(settings, 'BLOCKPAY_CLIENT_KEY', '')
        if not expected_key:
            return True
        client_key = request.headers.get('X-BlockPay-Client-Key')
        return client_key == expected_key


# Ensure the authenticated user owns the accessed business resource
class IsBusinessOwner(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and hasattr(request.user, 'business_profile'))

    def has_object_permission(self, request, view, obj):
        if not hasattr(request.user, 'business_profile'):
            return False

        # Support models with 'business' relation or BusinessProfile itself
        if hasattr(obj, 'business'):
            return obj.business == request.user.business_profile
        elif hasattr(obj, 'payroll_run'):
            return obj.payroll_run.business == request.user.business_profile
        elif hasattr(obj, 'user'):
            return obj.user == request.user
        return False

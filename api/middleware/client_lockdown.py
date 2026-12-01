import logging
from urllib.parse import urlparse
from django.conf import settings
from django.http import JsonResponse

logger = logging.getLogger('api')

# Endpoints exempt from client key requirement (admin, static assets, and OpenAPI documentation)
EXEMPT_PREFIXES = (
    '/admin/',
    '/static/',
    '/api/schema/',
    '/api/docs/',
    '/api/redoc/',
    '/favicon.ico',
)


class ClientLockdownMiddleware:
    # Restrict API access exclusively to approved frontend clients
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path

        # Allow non-API routes and documentation endpoints
        if not path.startswith('/api/') or any(path.startswith(prefix) for prefix in EXEMPT_PREFIXES):
            return self.get_response(request)

        # Allow preflight CORS OPTIONS requests
        if request.method == 'OPTIONS':
            return self.get_response(request)

        expected_client_key = getattr(settings, 'BLOCKPAY_CLIENT_KEY', '')

        # Check client key header
        client_key = request.headers.get('X-BlockPay-Client-Key')
        if not client_key or client_key != expected_client_key:
            logger.warning(
                f"Unauthorized client attempt blocked: path={path}, ip={self._get_client_ip(request)}"
            )
            return JsonResponse(
                {
                    'success': False,
                    'status_code': 403,
                    'error': 'Access denied: Direct script or unauthorized client access is prohibited. Valid X-BlockPay-Client-Key required.',
                    'code': 'UNAUTHORIZED_CLIENT_APPLICATION',
                },
                status=403,
            )

        # Validate origin or referer if present
        origin = request.headers.get('Origin')
        referer = request.headers.get('Referer')

        if origin:
            if not self._is_origin_allowed(origin):
                logger.warning(f"Forbidden origin blocked: origin={origin}, path={path}")
                return JsonResponse(
                    {
                        'success': False,
                        'status_code': 403,
                        'error': f'Access denied: Origin "{origin}" is not authorized to interact with BlockPay API.',
                        'code': 'FORBIDDEN_ORIGIN',
                    },
                    status=403,
                )
        elif referer:
            ref_parsed = urlparse(referer)
            ref_origin = f"{ref_parsed.scheme}://{ref_parsed.netloc}"
            if not self._is_origin_allowed(ref_origin):
                logger.warning(f"Forbidden referer blocked: referer={referer}, path={path}")
                return JsonResponse(
                    {
                        'success': False,
                        'status_code': 403,
                        'error': f'Access denied: Referer origin "{ref_origin}" is not authorized.',
                        'code': 'FORBIDDEN_REFERER',
                    },
                    status=403,
                )

        return self.get_response(request)

    def _is_origin_allowed(self, origin: str) -> bool:
        allowed = getattr(settings, 'CORS_ALLOWED_ORIGINS', [])
        clean_origin = origin.rstrip('/')
        clean_allowed = [o.rstrip('/') for o in allowed]

        if clean_origin in clean_allowed:
            return True

        # Allow same host if requested locally
        origin_netloc = urlparse(clean_origin).netloc
        local_hosts = ('localhost:8000', '127.0.0.1:8000', 'localhost:3000', 'localhost:5173')
        return origin_netloc in local_hosts

    def _get_client_ip(self, request) -> str:
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            return x_forwarded_for.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR', '')

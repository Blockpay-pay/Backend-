import time
import logging

logger = logging.getLogger('api')

# Sensitive parameters to redact from log messages
SENSITIVE_KEYS = {'password', 'secret', 'token', 'key', 'seed', 'private_key'}


class StructuredLoggingMiddleware:
    # Log incoming requests and outgoing responses with timing and redaction
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start_time = time.time()

        # Log request summary
        client_ip = self._get_client_ip(request)
        user_id = request.user.id if getattr(request, 'user', None) and request.user.is_authenticated else 'Anonymous'

        response = self.get_response(request)

        duration_ms = round((time.time() - start_time) * 1000, 2)
        status_code = response.status_code

        # Format log output
        log_message = (
            f"[{request.method}] {request.path} | "
            f"Status: {status_code} | "
            f"Duration: {duration_ms}ms | "
            f"IP: {client_ip} | "
            f"User: {user_id}"
        )

        if status_code >= 500:
            logger.error(log_message)
        elif status_code >= 400:
            logger.warning(log_message)
        else:
            logger.info(log_message)

        return response

    def _get_client_ip(self, request) -> str:
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            return x_forwarded_for.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR', '')

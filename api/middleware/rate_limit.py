import time
import logging
from collections import defaultdict
from django.conf import settings
from django.http import JsonResponse
from django.core.cache import cache

logger = logging.getLogger('api')

class RateLimitMiddleware:
    """
    High-performance IP and token-based rate limiting middleware.
    Protects BlockPay REST API endpoints against denial-of-service,
    credential stuffing, and brute force spam.
    """
    def __init__(self, get_response):
        self.get_response = get_response
        # Fallback local in-memory sliding window when cache is not persistent
        self.local_buckets = defaultdict(list)

    def __call__(self, request):
        path = request.path

        # Only rate limit /api/ routes
        if not path.startswith('/api/'):
            return self.get_response(request)

        # Allow preflight CORS OPTIONS requests
        if request.method == 'OPTIONS':
            return self.get_response(request)

        client_ip = self._get_client_ip(request)

        # Determine limit and window based on route sensitivity
        if path.startswith('/api/auth/'):
            max_requests = 20      # 20 auth attempts
            window_seconds = 60    # per minute
            limit_name = 'auth'
        elif '/execute/' in path or '/pay/' in path:
            max_requests = 30      # 30 settlement calls
            window_seconds = 60    # per minute
            limit_name = 'settlement'
        else:
            max_requests = 120     # 120 general api calls
            window_seconds = 60    # per minute
            limit_name = 'general'

        cache_key = f"rate_limit:{limit_name}:{client_ip}"
        now = time.time()

        try:
            # Try Django cache first
            timestamps = cache.get(cache_key, [])
            valid_timestamps = [t for t in timestamps if now - t < window_seconds]

            if len(valid_timestamps) >= max_requests:
                logger.warning(
                    f"Rate limit exceeded: IP={client_ip}, route={path}, limit={max_requests}/{window_seconds}s"
                )
                retry_after = int(window_seconds - (now - valid_timestamps[0])) + 1
                response = JsonResponse(
                    {
                        'success': False,
                        'status_code': 429,
                        'error': f'Too many requests. Rate limit exceeded ({max_requests} requests per {window_seconds}s).',
                        'code': 'RATE_LIMIT_EXCEEDED',
                        'retry_after_seconds': retry_after,
                    },
                    status=429,
                )
                response['Retry-After'] = str(retry_after)
                return response

            valid_timestamps.append(now)
            cache.set(cache_key, valid_timestamps, timeout=window_seconds + 5)
        except Exception:
            # In-memory sliding window fallback
            bucket = self.local_buckets[cache_key]
            valid_timestamps = [t for t in bucket if now - t < window_seconds]
            if len(valid_timestamps) >= max_requests:
                retry_after = int(window_seconds - (now - valid_timestamps[0])) + 1
                response = JsonResponse(
                    {
                        'success': False,
                        'status_code': 429,
                        'error': f'Too many requests. Rate limit exceeded.',
                        'code': 'RATE_LIMIT_EXCEEDED',
                        'retry_after_seconds': retry_after,
                    },
                    status=429,
                )
                response['Retry-After'] = str(retry_after)
                return response
            valid_timestamps.append(now)
            self.local_buckets[cache_key] = valid_timestamps

        response = self.get_response(request)
        response['X-RateLimit-Limit'] = str(max_requests)
        response['X-RateLimit-Remaining'] = str(max(0, max_requests - len(valid_timestamps)))
        return response

    def _get_client_ip(self, request) -> str:
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            return x_forwarded_for.split(',')[0].strip()
        return request.META.get('REMOTE_ADDR', '127.0.0.1')

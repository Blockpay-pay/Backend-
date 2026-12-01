from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView

urlpatterns = [
    # Admin interface
    path('admin/', admin.site.urls),

    # BlockPay REST API & Swagger documentation
    path('api/', include('api.urls')),

    # Root redirect to interactive API documentation (React frontend is decoupled)
    path('', RedirectView.as_view(url='/api/docs/', permanent=False), name='api-root-redirect'),
]

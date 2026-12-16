from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse

urlpatterns = [
    path('', lambda r: JsonResponse({'status': 'EcoCollecte API OK'})),
    path('admin/', admin.site.urls),
    path('api/v1/', include('api.urls')),
]
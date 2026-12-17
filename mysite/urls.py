"""
URL configuration for mysite project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, include

urlpatterns = [
    # El panel de Django va en la dirección del .env (ADMIN_URL), no en /admin/
    path(settings.ADMIN_URL, admin.site.urls),
    path('', include('gestion.urls')),
    # Solo salir. No se publican «he olvidado mi contraseña» ni el resto de páginas de cuentas de Django:
    # la web no envía correos y las contraseñas las cambia Oficina desde Empleados
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),
]
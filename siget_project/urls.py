from django.contrib import admin
from django.urls import path, include, re_path
from django.contrib.auth import views as auth_views

from gestion.views_sistema import media_protegida

urlpatterns = [
    path('admin/', admin.site.urls),
    path('login/', auth_views.LoginView.as_view(template_name='registration/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),
    # Certificados y adjuntos: solo con sesión y rol operativo; nunca como archivo estático público.
    re_path(r'^media/(?P<ruta>.+)$', media_protegida, name='media_protegida'),
    path('', include('gestion.urls')),
]

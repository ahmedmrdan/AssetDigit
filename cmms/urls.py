from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views
from django.conf.urls.i18n import i18n_patterns
from maintenance import views as maint_views

from maintenance import views_mobile as mob
from maintenance import views_qr

urlpatterns = [
    path('i18n/', include('django.conf.urls.i18n')),
    path('manifest.webmanifest', mob.manifest, name='pwa_manifest'),
    path('sw.js', mob.service_worker, name='pwa_sw'),
    path('q/<str:token>/', views_qr.qr_public, name='qr_public'),
]

class AppLoginView(auth_views.LoginView):
    template_name = 'maintenance/login.html'

    def get_success_url(self):
        nxt = self.get_redirect_url()
        if nxt:
            return nxt
        p = getattr(self.request.user, 'profile', None)
        if p and p.role == 'operator' and not self.request.user.is_staff:
            return '/m/'
        return super().get_success_url()


urlpatterns += i18n_patterns(
    path('admin/', admin.site.urls),
    path('login/', AppLoginView.as_view(), name='login'),
    path('logout/', maint_views.custom_logout, name='logout'),
    path('', include('maintenance.urls')),
    prefix_default_language=False,
)

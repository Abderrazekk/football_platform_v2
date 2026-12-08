from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

# Nom de l'application pour utiliser les URLs comme accounts:login
app_name = "accounts"

urlpatterns = [
    # Inscription
    path("register/", views.register_view, name="register"),

    # Connexion (vue int?gr?e Django)
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="accounts/login.html",
            redirect_authenticated_user=True,
        ),
        name="login",
    ),

    # D?connexion (vue int?gr?e Django)
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),

    # Profil utilisateur
    path("profile/", views.profile_view, name="profile"),
]

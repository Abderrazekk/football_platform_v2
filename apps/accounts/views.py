from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import login
from django.shortcuts import redirect, render


def register_view(request):
    """
    Vue d'inscription.
    - GET  : afficher le formulaire vide
    - POST : valider, cr?er l'utilisateur, puis connecter automatiquement
    """
    # Si l'utilisateur est d?j? connect?, on le redirige
    if request.user.is_authenticated:
        return redirect("matches:predict")

    if request.method == "POST":
        # On cr?e le formulaire avec les donn?es envoy?es (POST)
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            # Connexion automatique apr?s inscription
            login(request, user)
            messages.success(request, f"Bienvenue {user.username} ! Votre compte a ?t? cr??.")
            return redirect("matches:predict")
    else:
        # Afficher un formulaire vide
        form = UserCreationForm()

    return render(request, "accounts/register.html", {"form": form})


@login_required
def profile_view(request):
    """
    Page profil simple (accessible seulement si connect?).
    """
    return render(request, "accounts/profile.html")

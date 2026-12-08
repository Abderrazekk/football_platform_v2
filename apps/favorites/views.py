from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from apps.matches.services import recent_form
from .forms import FavoriteTeamForm
from .models import FavoriteTeam


@login_required
def favorite_list(request):
    """
    READ (liste) : afficher les ?quipes favorites de l'utilisateur connect?.
    """
    favorites = (
        FavoriteTeam.objects.filter(user=request.user)
        .select_related("team")
        .order_by("priority", "team__name")
    )

    # Pr?parer les donn?es pour le template (favori + forme des 5 derniers matchs)
    items = []
    for fav in favorites:
        items.append({
            "favorite": fav,
            "form_5": recent_form(fav.team, n=5),
        })

    return render(request, "favorites/list.html", {"items": items})


@login_required
def favorite_create(request):
    """
    CREATE : ajouter une ?quipe favorite.
    """
    if request.method == "POST":
        form = FavoriteTeamForm(request.POST, user=request.user)
        if form.is_valid():
            favorite = form.save(commit=False)
            favorite.user = request.user  # lier le favori ? l'utilisateur connect?
            favorite.save()
            messages.success(request, "?quipe ajout?e aux favoris.")
            return redirect("favorites:list")
    else:
        form = FavoriteTeamForm(user=request.user)

    return render(request, "favorites/form.html", {"form": form, "is_edit": False})


@login_required
def favorite_detail(request, pk):
    """
    READ (d?tail) : afficher un favori (seulement celui de l'utilisateur connect?).
    """
    favorite = get_object_or_404(
        FavoriteTeam.objects.select_related("team"),
        pk=pk,
        user=request.user,
    )
    form_5 = recent_form(favorite.team, n=5)
    return render(
        request,
        "favorites/detail.html",
        {"favorite": favorite, "form_5": form_5},
    )


@login_required
def favorite_update(request, pk):
    """
    UPDATE : modifier la note / priorit? d'un favori.
    """
    favorite = get_object_or_404(
        FavoriteTeam.objects.select_related("team"),
        pk=pk,
        user=request.user,
    )

    if request.method == "POST":
        form = FavoriteTeamForm(request.POST, instance=favorite, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Favori modifi?.")
            return redirect("favorites:list")
    else:
        form = FavoriteTeamForm(instance=favorite, user=request.user)

    return render(
        request,
        "favorites/form.html",
        {"form": form, "favorite": favorite, "is_edit": True},
    )


@login_required
def favorite_delete(request, pk):
    """
    DELETE : demander confirmation puis supprimer le favori.
    """
    favorite = get_object_or_404(
        FavoriteTeam.objects.select_related("team"),
        pk=pk,
        user=request.user,
    )

    if request.method == "POST":
        favorite.delete()
        messages.success(request, "Favori supprim?.")
        return redirect("favorites:list")

    return render(request, "favorites/confirm_delete.html", {"favorite": favorite})

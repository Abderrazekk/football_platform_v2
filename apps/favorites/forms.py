from django import forms

from apps.matches.models import Team
from .models import FavoriteTeam


class FavoriteTeamForm(forms.ModelForm):
    """
    Formulaire ModelForm pour ajouter/modifier une ?quipe favorite.
    """

    class Meta:
        model = FavoriteTeam
        fields = ["team", "priority", "note"]
        labels = {
            "team": "?quipe",
            "priority": "Priorit?",
            "note": "Note (optionnelle)",
        }
        widgets = {
            "team": forms.Select(attrs={"class": "form-select"}),
            "priority": forms.Select(attrs={"class": "form-select"}),
            "note": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Ex: suivre les r?sultats cette saison...",
                    "maxlength": 200,
                }
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

        # Afficher les ?quipes tri?es par nom
        self.fields["team"].queryset = Team.objects.all().order_by("name")

        # En modification, on emp?che de changer l'?quipe
        if self.instance and self.instance.pk:
            self.fields["team"].disabled = True

    def clean_team(self):
        """
        Emp?cher l'ajout en double du m?me favori pour le m?me utilisateur.
        """
        team = self.cleaned_data.get("team")

        # V?rification seulement lors de la cr?ation
        if not self.instance.pk and self.user and team:
            existe = FavoriteTeam.objects.filter(user=self.user, team=team).exists()
            if existe:
                raise forms.ValidationError("Cette ?quipe est d?j? dans vos favoris.")

        return team

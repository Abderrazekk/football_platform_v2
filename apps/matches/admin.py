from django.contrib import admin

from .models import Match, Prediction, Season, Team


@admin.register(Season)
class SeasonAdmin(admin.ModelAdmin):
    list_display = ("name", "is_current")
    list_filter = ("is_current",)
    search_fields = ("name",)


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("name", "cluster_label")
    search_fields = ("name",)
    list_filter = ("cluster_label",)


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = (
        "match_date",
        "season",
        "home_team",
        "away_team",
        "home_goals",
        "away_goals",
        "result",
        "is_played",
    )
    list_filter = ("season", "is_played", "result")
    search_fields = ("home_team__name", "away_team__name")
    list_per_page = 10


@admin.register(Prediction)
class PredictionAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "user",
        "home_team",
        "away_team",
        "predicted_result",
        "actual_result",
        "model_version",
    )
    list_filter = ("predicted_result", "actual_result", "model_version", "created_at")
    search_fields = ("user__username", "home_team__name", "away_team__name")
    list_per_page = 10

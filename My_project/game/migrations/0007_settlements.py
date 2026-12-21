import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def move_existing_progress(apps, schema_editor):
    Settlement = apps.get_model("game", "Settlement")
    PlayerProfile = apps.get_model("game", "PlayerProfile")
    SettlementProject = apps.get_model("game", "SettlementProject")
    database = schema_editor.connection.alias
    starter = Settlement.objects.using(database).create(
        name="Деревня новичков", name_key="деревня новичков", is_starter=True,
    )
    PlayerProfile.objects.using(database).update(settlement_id=starter.pk)
    SettlementProject.objects.using(database).update(settlement_id=starter.pk)


class Migration(migrations.Migration):
    dependencies = [
        ("game", "0006_playerprofile_third_profession_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Settlement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=50)),
                ("name_key", models.CharField(editable=False, max_length=150, unique=True)),
                ("is_starter", models.BooleanField(default=False)),
                ("owner", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="owned_settlements", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(condition=models.Q(("is_starter", True)), fields=("is_starter",), name="unique_starter_settlement"),
                ],
            },
        ),
        migrations.AddField(
            model_name="playerprofile", name="settlement",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="residents", to="game.settlement"),
        ),
        migrations.AddField(
            model_name="settlementproject", name="settlement",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="projects", to="game.settlement"),
        ),
        migrations.RunPython(move_existing_progress),
        migrations.AlterField(
            model_name="playerprofile", name="settlement",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="residents", to="game.settlement"),
        ),
        migrations.AlterField(
            model_name="settlementproject", name="settlement",
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="projects", to="game.settlement"),
        ),
        migrations.AlterField(
            model_name="settlementproject", name="slug",
            field=models.SlugField(max_length=40),
        ),
        migrations.AlterField(
            model_name="settlementproject", name="order",
            field=models.PositiveSmallIntegerField(),
        ),
        migrations.AddConstraint(
            model_name="settlementproject",
            constraint=models.UniqueConstraint(fields=("settlement", "slug"), name="unique_settlement_project_slug"),
        ),
        migrations.AddConstraint(
            model_name="settlementproject",
            constraint=models.UniqueConstraint(fields=("settlement", "order"), name="unique_settlement_project_order"),
        ),
    ]

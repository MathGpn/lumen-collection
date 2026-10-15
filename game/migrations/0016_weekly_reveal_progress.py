from django.db import migrations, models


def complete_existing_openings(apps, schema_editor):
    # Already attributed capsules must not be presented as a new weekly opening.
    apps.get_model("game", "WeeklyOpening").objects.using(schema_editor.connection.alias).update(
        revealed_count=5
    )


class Migration(migrations.Migration):
    dependencies = [("game", "0015_weekly_streak_pity_quick_sales")]

    operations = [
        migrations.AddField(
            model_name="weeklyopening",
            name="revealed_count",
            field=models.PositiveSmallIntegerField(default=0, db_default=0),
        ),
        migrations.RunPython(complete_existing_openings, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="weeklyopening",
            constraint=models.CheckConstraint(
                condition=models.Q(revealed_count__lte=5), name="weekly_reveals_bounded"
            ),
        ),
    ]

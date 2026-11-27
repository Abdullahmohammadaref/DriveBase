# Expense/earning entries get an optional tax rate (27 Nov 2026, "repairs in" profit without VAT)

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('manager', '0083_cash_book_settings'),
    ]

    operations = [
        migrations.AddField(
            model_name='vehicleexpenseearning',
            name='tax',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='vehicle_expenses_earnings', to='manager.taxpercentage', verbose_name='tax'),
        ),
    ]

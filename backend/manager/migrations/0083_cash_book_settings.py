# Cash book overview settings (27 Nov 2026): a new table, no change to existing tables

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('manager', '0082_sale_invoice_counter'),
    ]

    operations = [
        migrations.CreateModel(
            name='CashBookSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('opening_balance', models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True, verbose_name='opening balance')),
                ('opening_date', models.DateField(blank=True, null=True, verbose_name='opening date')),
                ('business', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='cash_book_settings', to='manager.business', verbose_name='business')),
                ('cash_payment_method', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='manager.paymentmethod', verbose_name='cash payment method')),
            ],
            options={
                'verbose_name': 'cash book settings',
                'verbose_name_plural': 'cash book settings',
            },
        ),
    ]

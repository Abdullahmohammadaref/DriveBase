from django.db import migrations


def sync_transaction_categories(apps, schema_editor):
    """Synchronize category/category_fk and subcategory/subcategory_fk across existing rows."""
    Transaction = apps.get_model("manager", "Transaction")
    Category = apps.get_model("manager", "Category")
    Subcategory = apps.get_model("manager", "Subcategory")

    # Prefer active choices when matching by name
    cats_by_key = {}
    for cat in Category.objects.order_by("-is_active", "id").iterator():
        key = (cat.business_id, (cat.name or "").strip().lower())
        cats_by_key.setdefault(key, cat)

    subs_by_cat_key = {}
    subs_by_biz_counts = {}
    subs_by_biz = {}
    for sub in Subcategory.objects.select_related("category").order_by("-is_active", "id").iterator():
        sub_lower = (sub.name or "").strip().lower()
        cat_key = (sub.business_id, sub.category_id, sub_lower)
        subs_by_cat_key.setdefault(cat_key, sub)
        biz_key = (sub.business_id, sub_lower)
        subs_by_biz_counts[biz_key] = subs_by_biz_counts.get(biz_key, 0) + 1
        subs_by_biz.setdefault(biz_key, sub)

    to_update = []
    qs = Transaction.objects.select_related("category_fk", "subcategory_fk", "subcategory_fk__category")
    for tx in qs.iterator(chunk_size=500):
        orig_cat_id = tx.category_fk_id
        orig_cat = tx.category
        orig_sub_id = tx.subcategory_fk_id
        orig_sub = tx.subcategory

        if tx.category_fk_id:
            tx.category = tx.category_fk.name
        elif (tx.category or "").strip():
            matched_cat = cats_by_key.get((tx.business_id, tx.category.strip().lower()))
            if matched_cat:
                tx.category_fk_id = matched_cat.id
                tx.category = matched_cat.name

        if tx.subcategory_fk_id:
            tx.subcategory = tx.subcategory_fk.name
            if not tx.category_fk_id and tx.subcategory_fk.category_id:
                tx.category_fk_id = tx.subcategory_fk.category_id
                tx.category = tx.subcategory_fk.category.name
        elif (tx.subcategory or "").strip():
            sub_lower = tx.subcategory.strip().lower()
            matched_sub = None
            if tx.category_fk_id:
                matched_sub = subs_by_cat_key.get((tx.business_id, tx.category_fk_id, sub_lower))
            elif subs_by_biz_counts.get((tx.business_id, sub_lower)) == 1:
                matched_sub = subs_by_biz.get((tx.business_id, sub_lower))
            if matched_sub:
                tx.subcategory_fk_id = matched_sub.id
                tx.subcategory = matched_sub.name
                if not tx.category_fk_id:
                    tx.category_fk_id = matched_sub.category_id
                    tx.category = matched_sub.category.name

        if (
            tx.category_fk_id != orig_cat_id
            or tx.category != orig_cat
            or tx.subcategory_fk_id != orig_sub_id
            or tx.subcategory != orig_sub
        ):
            to_update.append(tx)

    if to_update:
        Transaction.objects.bulk_update(
            to_update, ["category_fk", "category", "subcategory_fk", "subcategory"], batch_size=500
        )


class Migration(migrations.Migration):

    dependencies = [
        ("manager", "0091_document_brand_kit_and_attestation"),
    ]

    operations = [
        migrations.RunPython(sync_transaction_categories, migrations.RunPython.noop),
    ]

"""
Bank file import: one pipeline for every bank file format.

Plan: .agents/artifacts/bank-file-import/BANK_FILE_IMPORT_PLAN.md

    rows.py         BankRow / BankFile: what every parser produces
    csv_formats.py  StarMoney CSV (built-in format) and the number/date readers
    detect.py       which format a file is
    keys.py         duplicate keys, counting identical rows, matching against stored rows
    service.py      inspect a file / import it (parse -> match -> save)
"""

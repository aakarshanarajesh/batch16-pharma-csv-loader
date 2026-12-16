
# Batch 16 Pharma CSV Loader

## Overview

An automated CSV-to-PostgreSQL ingestion pipeline
for Life Sciences Commercial Operations.

## Features

- External configuration management
- CSV file size and schema validation
- Data cleansing using pandas
- Missing value handling
- Mixed-date normalization
- Duplicate record removal
- Financial net amount calculation
- Idempotent database ingestion
- Audit logging
- File archiving and rejection

## Technologies

Python, Pandas, PostgreSQL, SQLAlchemy, Git and GitHub.

## Execution

1. Install dependencies:
   python -m pip install -r requirements.txt

2. Copy settings.example.ini to settings.ini
   and configure PostgreSQL credentials.

3. Place CSV files inside data/incoming/.

4. Execute:
   python src/csv_to_db_loader.py

## Expected Results

- Raw records: 7
- Missing mandatory records removed: 1
- Duplicate records removed: 1
- Clean records loaded: 5
- Successful files: 1
- Rejected files: 1

## Author

Aakarshana R - Batch 16

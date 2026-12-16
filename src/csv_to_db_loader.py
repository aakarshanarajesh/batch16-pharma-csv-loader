
#################################################################
# Script Name   : csv_to_db_loader.py
# Objective     : Automate CSV validation, data cleansing,
#                 database ingestion, auditing and archiving.
# Created By    : Aakarshana R
# Created Date  : 16-12-2026
# Modified By   : NA
# Modified Date : NA
# Comments      : Batch 16 Python Task 2
#################################################################

# Pseudocode:
# 1. Read configuration settings.
# 2. Create required directories.
# 3. Initialize logging.
# 4. Establish PostgreSQL connection.
# 5. Initialize target and audit tables.
# 6. Scan incoming CSV files.
# 7. Validate file size and schema.
# 8. Clean and normalize data.
# 9. Handle missing values and convert data types.
# 10. Standardize dates and remove duplicates.
# 11. Calculate financial net amount.
# 12. Load cleaned records into PostgreSQL.
# 13. Insert audit records.
# 14. Archive successful files and reject invalid files.
# 15. Release database resources.


# Import required libraries

import configparser
import logging
import sys
import shutil
import pandas as pd

from pathlib import Path
from datetime import datetime
from sqlalchemy import create_engine, text, bindparam
from sqlalchemy.engine import URL


# ============================================================
# PART A: CONFIGURATION, LOGGING AND SCHEMA INITIALIZATION
# ============================================================

# Locate project directory and configuration file

base_dir = Path(__file__).resolve().parent.parent
config_path = base_dir / "config" / "settings.ini"

# Read configuration settings

config = configparser.ConfigParser(interpolation=None)

if not config.read(config_path):
    raise FileNotFoundError("settings.ini not found")

# Extract database credentials

host = config["database"]["host"]
port = config["database"]["port"]
dbname = config["database"]["dbname"]
user = config["database"]["user"]
password = config["database"]["password"]

# Extract operational paths

incoming_dir = base_dir / config["paths"]["incoming_dir"]
archive_dir = base_dir / config["paths"]["archive_dir"]
rejected_dir = base_dir / config["paths"]["rejected_dir"]
sql_init_file = base_dir / config["paths"]["sql_init_file"]
log_file = base_dir / config["paths"]["log_file"]

# Extract minimum file size threshold

min_file_size_kb = config.getfloat(
    "validation", "min_file_size_kb"
)

# Create required directories

incoming_dir.mkdir(parents=True, exist_ok=True)
archive_dir.mkdir(parents=True, exist_ok=True)
rejected_dir.mkdir(parents=True, exist_ok=True)
log_file.parent.mkdir(parents=True, exist_ok=True)

# Generate timestamped log filename

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

timestamped_log = (
    log_file.parent /
    f"{Path(__file__).stem}_{timestamp}.log"
)

# Configure logging to file and terminal

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(log_file),
        logging.FileHandler(timestamped_log),
        logging.StreamHandler(sys.stdout)
    ]
)

logging.info("Configuration loaded successfully.")
logging.info("Required directories initialized.")

# Construct PostgreSQL connection URL

db_url = URL.create(
    drivername="postgresql+psycopg2",
    username=user,
    password=password,
    host=host,
    port=int(port),
    database=dbname
)

# Establish database connection

try:
    logging.info("Initializing database connection...")

    engine = create_engine(db_url)

    with engine.connect() as conn:
        logging.info(
            "Database connection established successfully."
        )

except Exception as e:
    logging.error("Database connection failed: %s", e)
    sys.exit(1)

# Initialize target and audit tables

try:
    logging.info("Initializing database schema...")

    sql_script = sql_init_file.read_text(
        encoding="utf-8"
    )

    with engine.begin() as conn:
        conn.exec_driver_sql(sql_script)

    logging.info(
        "Target and audit tables created successfully."
    )

except Exception as e:
    logging.error("Schema initialization failed: %s", e)
    engine.dispose()
    sys.exit(1)


# ============================================================
# PART B: CSV FILE VALIDATION GATE
# ============================================================

# Define required CSV columns

required_columns = {
    "order_id",
    "hcp_name",
    "territory",
    "drug_code",
    "vials_qty",
    "unit_price",
    "rebate_pct",
    "order_date",
    "status"
}


# Function to insert audit records

def insert_audit(conn, file_name, file_size_kb,
                 status, rows_read, rows_loaded, remarks):

    query = text("""
        INSERT INTO csv_load_audit
        (
            file_name,
            file_size_kb,
            status,
            rows_read,
            rows_loaded,
            remarks
        )
        VALUES
        (
            :file_name,
            :file_size_kb,
            :status,
            :rows_read,
            :rows_loaded,
            :remarks
        )
    """)

    conn.execute(query, {
        "file_name": file_name,
        "file_size_kb": file_size_kb,
        "status": status,
        "rows_read": rows_read,
        "rows_loaded": rows_loaded,
        "remarks": remarks
    })


# Function to move files without overwriting existing files

def move_file(file_path, destination_dir):

    destination = destination_dir / file_path.name

    if destination.exists():

        unique_timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        destination = destination_dir / (
            f"{file_path.stem}_{unique_timestamp}"
            f"{file_path.suffix}"
        )

    shutil.move(str(file_path), str(destination))


# Function to reject invalid CSV files

def reject_file(file_path, file_size_kb,
                remarks, rows_read=0):

    # Move file to rejected directory

    move_file(file_path, rejected_dir)

    # Record warning message

    logging.warning(
        "Rejected file: %s | Reason: %s",
        file_path.name,
        remarks
    )

    # Insert rejection audit record

    with engine.begin() as conn:

        insert_audit(
            conn,
            file_path.name,
            file_size_kb,
            "REJECTED",
            rows_read,
            0,
            remarks
        )


# Function to validate incoming CSV files

def validate_csv(file_path):

    # Calculate file size in kilobytes

    file_size_kb = round(
        file_path.stat().st_size / 1024.0, 2
    )

    logging.info(
        "Validating file: %s | Size: %.2f KB",
        file_path.name,
        file_size_kb
    )

    # Gate 1: Validate minimum file size

    if file_size_kb < min_file_size_kb:

        reject_file(
            file_path,
            file_size_kb,
            "File size below minimum KB threshold"
        )

        return False, file_size_kb

    # Gate 2: Validate CSV column schema

    try:
        header = pd.read_csv(file_path, nrows=0)

    except (pd.errors.ParserError,
            pd.errors.EmptyDataError,
            UnicodeError) as e:

        reject_file(
            file_path,
            file_size_kb,
            f"Invalid CSV header: {e}"
        )

        return False, file_size_kb

    # Identify missing required columns

    actual_columns = set(header.columns)

    missing_columns = required_columns - actual_columns

    if missing_columns:

        reject_file(
            file_path,
            file_size_kb,
            "Missing required columns: " +
            ", ".join(sorted(missing_columns))
        )

        return False, file_size_kb

    logging.info(
        "Validation passed: %s",
        file_path.name
    )

    return True, file_size_kb


# ============================================================
# PART C: TABULAR CLEANSING, TRANSFORMATION AND DEDUPLICATION
# ============================================================

# Function to clean and transform CSV data

def clean_csv(df):

    # Capture initial row count

    rows_read = len(df)

    logging.info("Rows read: %s", rows_read)

    # Define string columns

    string_columns = [
        "order_id",
        "hcp_name",
        "territory",
        "drug_code",
        "status"
    ]

    # Remove whitespace and convert values to uppercase

    for col in string_columns:

        df[col] = (
            df[col]
            .astype("string")
            .str.strip()
            .str.upper()
        )

        df[col] = df[col].replace("", pd.NA)

    logging.info("String normalization completed.")

    # Remove records with missing mandatory fields

    before_drop = len(df)

    df = df.dropna(
        subset=["order_id", "drug_code"]
    ).copy()

    dropped_rows = before_drop - len(df)

    logging.info(
        "Rows dropped due to missing mandatory fields: %s",
        dropped_rows
    )

    # Convert missing rebate values to zero

    df["rebate_pct"] = pd.to_numeric(
        df["rebate_pct"]
    ).fillna(0.00)

    # Convert numeric columns to required data types

    df["vials_qty"] = df["vials_qty"].astype(int)

    df["unit_price"] = df["unit_price"].astype(float)

    df["rebate_pct"] = df["rebate_pct"].astype(float)

    logging.info(
        "Numeric data type conversion completed."
    )

    # Standardize mixed date formats

    df["order_date"] = pd.to_datetime(
        df["order_date"],
        format="mixed",
        dayfirst=True
    ).dt.date

    logging.info("Date normalization completed.")

    # Remove duplicate order IDs

    before_dedup = len(df)

    df = df.drop_duplicates(
        subset=["order_id"],
        keep="last"
    ).copy()

    duplicates_removed = before_dedup - len(df)

    logging.info(
        "Duplicate rows removed: %s",
        duplicates_removed
    )

    # Calculate financial net amount

    df["net_amount"] = (
        df["vials_qty"]
        * df["unit_price"]
        * (1 - df["rebate_pct"] / 100.0)
    ).round(2)

    logging.info("Net amount calculation completed.")

    # Rename status column to match database schema

    df = df.rename(
        columns={"status": "order_status"}
    )

    # Select destination table columns

    df = df[
        [
            "order_id",
            "hcp_name",
            "territory",
            "drug_code",
            "vials_qty",
            "unit_price",
            "rebate_pct",
            "net_amount",
            "order_date",
            "order_status"
        ]
    ]

    # Verify remaining mandatory database fields

    if df.isna().any().any():
        raise ValueError(
            "Cleaned records contain missing mandatory values"
        )

    # Capture final cleaned row count

    rows_loaded = len(df)

    logging.info(
        "Cleansing completed. Rows ready for loading: %s",
        rows_loaded
    )

    return df, rows_read, rows_loaded


# ============================================================
# PART D: IDEMPOTENT DATABASE INGESTION, AUDIT AND ARCHIVING
# ============================================================

# Function to load cleaned data into PostgreSQL

def load_to_database(clean_df, file_path,
                     file_size_kb, rows_read,
                     rows_loaded):

    # Extract order IDs

    order_ids = clean_df["order_id"].tolist()

    logging.info(
        "Starting database ingestion: %s",
        file_path.name
    )

    # Begin database transaction

    with engine.begin() as conn:

        # Delete existing matching records
        # to prevent primary key conflicts

        if order_ids:

            delete_query = text("""
                DELETE FROM pharma_clean_orders
                WHERE order_id IN :order_ids
            """).bindparams(
                bindparam("order_ids", expanding=True)
            )

            result = conn.execute(
                delete_query,
                {"order_ids": order_ids}
            )

            logging.info(
                "Existing matching records deleted: %s",
                result.rowcount
            )

        # Insert cleaned records into target table

        clean_df.to_sql(
            name="pharma_clean_orders",
            con=conn,
            if_exists="append",
            index=False
        )

        logging.info(
            "Rows inserted into pharma_clean_orders: %s",
            rows_loaded
        )

        # Insert successful audit record

        insert_audit(
            conn,
            file_path.name,
            file_size_kb,
            "SUCCESS",
            rows_read,
            rows_loaded,
            "Loaded successfully after cleansing and deduplication"
        )

        logging.info("SUCCESS audit record inserted.")

    # Confirm database transaction completion

    logging.info("Database transaction completed.")

    # Archive successfully processed CSV

    move_file(file_path, archive_dir)

    logging.info(
        "File archived successfully: %s",
        file_path.name
    )


# ============================================================
# MAIN PIPELINE EXECUTION
# ============================================================

def main():

    logging.info("Starting CSV ingestion pipeline.")

    # Scan incoming directory

    csv_files = sorted(incoming_dir.glob("*.csv"))

    logging.info(
        "Found %s CSV files in incoming directory.",
        len(csv_files)
    )

    # Process each incoming CSV file

    for file_path in csv_files:

        # Part B: Validate incoming CSV

        try:

            is_valid, file_size_kb = validate_csv(
                file_path
            )

        except Exception as e:

            logging.error(
                "Validation or rejection failed for %s: %s",
                file_path.name,
                e
            )

            continue

        if not is_valid:
            continue

        # Part C: Read and clean valid CSV

        rows_read = 0

        try:

            raw_df = pd.read_csv(file_path)

            rows_read = len(raw_df)

            clean_df, rows_read, rows_loaded = clean_csv(
                raw_df
            )

        except (ValueError, TypeError,
                pd.errors.ParserError,
                pd.errors.EmptyDataError,
                UnicodeError) as e:

            try:

                reject_file(
                    file_path,
                    file_size_kb,
                    f"CSV cleansing failed: {e}",
                    rows_read
                )

            except Exception as reject_error:

                logging.error(
                    "File rejection failed: %s",
                    reject_error
                )

            continue

        # Display cleaned records through logging

        logging.info(
            "Cleaned data:\n%s",
            clean_df.to_string(index=False)
        )

        # Part D: Load, audit and archive

        try:

            load_to_database(
                clean_df,
                file_path,
                file_size_kb,
                rows_read,
                rows_loaded
            )

        except Exception as e:

            logging.error(
                "Ingestion or archival failed for %s: %s",
                file_path.name,
                e
            )

            continue

    logging.info("CSV ingestion pipeline completed.")


# ============================================================
# SCRIPT ENTRY POINT
# ============================================================

if __name__ == "__main__":

    try:
        main()

    finally:

        # Release database resources

        engine.dispose()

        logging.info("Database resources released.")

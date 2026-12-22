#!/usr/bin/env python3
"""main_wrapper.py

Python rewrite of main_wrapper.sh.
This script uses Python modules instead of shell commands or external scripts.

Dependencies:
- paramiko
- mysql-connector-python or pymysql
- pyodbc or microsoftaccessdb

Note: ACCDB access requires a supported Python driver/library for Access files.
"""

from __future__ import annotations

import email
import email.policy
import gzip
import glob
import imaplib
import logging
import os
import re
import socket
import ssl
import sys
import zipfile
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

try:
    import paramiko
except ImportError:  # pragma: no cover
    paramiko = None

try:
    import mysql.connector as mysql_connector
except ImportError:  # pragma: no cover
    mysql_connector = None

try:
    import pymysql
    from pymysql.cursors import DictCursor
except ImportError:  # pragma: no cover
    pymysql = None
    DictCursor = None

try:
    import pyodbc
except ImportError:  # pragma: no cover
    pyodbc = None

try:
    import microsoftaccessdb
except ImportError:  # pragma: no cover
    microsoftaccessdb = None

REQUIRED_ENV_VARS = [
    "SSHKEY",
    "SSHUSER",
    "SSHHOST",
    "MAILUSER",
    "MAILPASS",
    "MAILHOST",
    "DBNAME",
    "DBUSER",
    "DBPASS",
]

REQUIRED_ACCESS_TABLES = [
    "Members",
    "Membership types",
    "Flight log",
    "Member transactions",
    "Glider List",
    "Tug List",
]

FIX_TABLE = {
    "Blackburn Brian": "Blackburn Bryan",
    "R. Brierley": "Brierley Russell",
    "carter rod": "Carter Rod",
    "Davis, Martin John": "Davis Martin",
    "Greig Darryl John": "Greig Darryl",
    "Gnaegi Jorg": "Gnaegi Joerg",
    "Hanbury R": "Hanbury Rob",
    "R Hanbury": "Hanbury Rob",
    "russell ian": "Russell Ian",
    "Lockyer Lawrence": "Lockyear Lawrence",
    "MacNeal Dennis": "Macneall Dennis",
    "McNeal Dennis": "McNeall Dennis",
    "McNeil Dennis": "McNeall Dennis",
    "Mclnnes Roy": "McInnes Roy",
    "saunders": "Saunders Kevin",
    "Kevin Saunders": "Saunders Kevin",
    "smoothy bob": "Smoothy Bob",
    "Thurkle Diane": "Thurkle Dianne",
    "kamp Peter": "Kamp Peter",
    "Spicer Shelly": "Spicer Shelley",
    "galloway": "Galloway Charles",
    "tif": "TIF",
    "Tif": "TIF",
    "tit": "TIF",
    "rti": "TIF",
    "visitor": "Visitor",
    "VISITOR": "Visitor",
    "wis`": "Visitor",
    "Sutherland Andrrew": "Sutherland Andrew",
    "Mcvey Lachlan": "McVey Lachlan",
    "marko Michael": "Marko Michael",
    "Jose matthew": "Jose Matthew",
    "Jose Mathew": "Jose Matthew",
    "Matt Jose": "Jose Matthew",
    "rubiano Armando": "Rubiano Armando",
}

REMOTE_DUMP_PATH = "/home/beverle1/tmp/bssdata.sql.gz"
REMOTE_MYSQL_COMMAND = "gunzip -c /home/beverle1/tmp/bssdata.sql.gz | mysql -u beverle1_bssdata beverle1_bssdata"
LOCAL_DUMP_NAME = "bssdata.sql"
LOCAL_GZIP_NAME = "bssdata.sql.gz"
ACCESS_FILE_NAME = "BSSDATA.accdb"
ZIP_PATTERN = "BSSDATA*.zip"

logging.basicConfig(fmt="%(levelname)s: %(message)s", level=logging.INFO)


class AccessReader:
    def __init__(self, path: Path) -> None:
        self.path = path
        if microsoftaccessdb is not None:
            self.driver = "microsoftaccessdb"
            self._db = self._open_microsoftaccessdb(path)
        elif pyodbc is not None:
            self.driver = "pyodbc"
            self._conn = self._open_pyodbc(path)
        else:
            raise RuntimeError(
                "No supported Access driver installed. Install pyodbc or microsoftaccessdb."
            )

    @staticmethod
    def _open_microsoftaccessdb(path: Path):
        if hasattr(microsoftaccessdb, "Database"):
            db = microsoftaccessdb.Database(str(path))
        else:
            db = microsoftaccessdb.MicrosoftAccessDatabase(str(path))
        if hasattr(db, "open"):
            db.open()
        return db

    @staticmethod
    def _open_pyodbc(path: Path):
        connection_string = (
            f"DRIVER={{Microsoft Access Driver (*.mdb, *.accdb)}};DBQ={path};"
        )
        return pyodbc.connect(connection_string, autocommit=True)

    def table_names(self) -> List[str]:
        if self.driver == "microsoftaccessdb":
            if hasattr(self._db, "table_names"):
                return list(self._db.table_names())
            if hasattr(self._db, "get_table_names"):
                return list(self._db.get_table_names())
            raise RuntimeError("Unable to enumerate tables from microsoftaccessdb")

        cursor = self._conn.cursor()
        tables = []
        for row in cursor.tables(tableType="TABLE"):
            if hasattr(row, "table_name") and row.table_name:
                tables.append(str(row.table_name))
            elif len(row) >= 3:
                tables.append(str(row[2]))
        return tables

    def rows(self, table_name: str) -> Iterable[Dict[str, Any]]:
        if self.driver == "microsoftaccessdb":
            if hasattr(self._db, "export_table"):
                for row in self._db.export_table(table_name):
                    if isinstance(row, dict):
                        yield row
                    else:
                        yield {k: v for k, v in row.items()}
                return
            if hasattr(self._db, "query"):
                cursor = self._db.query(f"SELECT * FROM [{table_name}]")
                for row in cursor:
                    yield row
                return
            raise RuntimeError("Unable to iterate rows from microsoftaccessdb")

        cursor = self._conn.cursor()
        cursor.execute(f"SELECT * FROM [{table_name}]")
        columns = [col[0] for col in cursor.description]
        for row in cursor:
            yield dict(zip(columns, row))

    def close(self) -> None:
        if self.driver == "microsoftaccessdb" and hasattr(self._db, "close"):
            self._db.close()
        elif self.driver == "pyodbc":
            self._conn.close()


def require_env_vars() -> Dict[str, str]:
    env = {}
    for name in REQUIRED_ENV_VARS:
        value = os.environ.get(name)
        if not value:
            logging.error("Environment variable %s missing", name)
            raise SystemExit(1)
        env[name] = value
    return env


def resolve_hostname(host: str) -> None:
    try:
        socket.getaddrinfo(host, None)
    except OSError as exc:
        logging.error("Cannot resolve hostname %s: %s", host, exc)
        raise SystemExit(1)


def fetch_email_attachments(mail_host: str, mail_user: str, mail_pass: str) -> List[Path]:
    if imaplib is None:
        raise RuntimeError("imaplib is required to fetch email attachments")

    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE

    logging.info("Connecting to IMAP host %s", mail_host)
    with imaplib.IMAP4_SSL(mail_host, 993, ssl_context=context) as connection:
        connection.login(mail_user, mail_pass)
        connection.select("INBOX")
        status, data = connection.search(None, "UNSEEN")
        if status != "OK":
            logging.info("No unseen messages found")
            return []

        message_ids = data[0].split()
        attachments: List[Path] = []

        for message_id in message_ids:
            status, parts = connection.fetch(message_id, "(RFC822)")
            if status != "OK" or not parts:
                continue

            message = email.message_from_bytes(parts[0][1], policy=email.policy.default)
            for part in message.iter_attachments():
                filename = part.get_filename()
                if not filename:
                    continue
                payload = part.get_payload(decode=True)
                if payload is None:
                    continue
                file_path = Path(filename)
                logging.info("Writing attachment %s", file_path)
                file_path.write_bytes(payload)
                attachments.append(file_path)

            connection.store(message_id, "+FLAGS", "\\Deleted")

        connection.expunge()
    return attachments


def find_zip_files() -> List[Path]:
    return [Path(path) for path in glob.glob(ZIP_PATTERN)]


def extract_zip_files(archives: List[Path]) -> None:
    for archive in archives:
        logging.info("Extracting %s", archive)
        with zipfile.ZipFile(archive, "r") as zf:
            zf.extractall(Path.cwd())
        archive.unlink()


def normalize_member_code(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    member_code = re.sub(r"\s+", " ", value).strip()
    return FIX_TABLE.get(member_code, member_code)


def lookup_member_id(member_code: Optional[str], column_name: str, members: Dict[str, Any]) -> Optional[Any]:
    if not member_code:
        return None
    normalized = normalize_member_code(member_code)
    return members.get(normalized)


def create_mysql_connection(user: str, password: str, database: str, host: str = "127.0.0.1"):
    if mysql_connector is not None:
        return mysql_connector.connect(user=user, password=password, database=database, host=host)
    if pymysql is not None:
        return pymysql.connect(
            user=user,
            password=password,
            database=database,
            host=host,
            cursorclass=DictCursor,
            autocommit=False,
        )
    raise RuntimeError("Install mysql-connector-python or pymysql to connect to MySQL")


def execute_cursor_query(cursor, query: str, params: Optional[tuple] = None) -> None:
    if params is None:
        cursor.execute(query)
    else:
        cursor.execute(query, params)


def import_accdb_to_mysql(conn, accdb_path: Path) -> None:
    reader = AccessReader(accdb_path)
    members: Dict[str, Any] = {}

    try:
        cursor = conn.cursor()

        logging.info("Loading table members...")
        execute_cursor_query(cursor, "DELETE FROM members")
        insert_members = (
            "INSERT INTO members (member_id, first_name, surname, initials, member_type, street_address, "
            "suburb, post_code, phone_number, fax_number, home_number, mobile_number, email_address, towpilot) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
        )
        for row in reader.rows("Members"):
            member_code = normalize_member_code(row.get("Member Code") or "")
            member_id = row.get("MemberID")
            members[member_code] = member_id
            values = (
                member_id,
                row.get("First name"),
                row.get("Surname"),
                row.get("Initials"),
                row.get("Member type"),
                row.get("Street Address"),
                row.get("Suburb"),
                row.get("Post code"),
                row.get("Phone number"),
                row.get("Fax number"),
                row.get("Home number"),
                row.get("MobilePhone"),
                row.get("email"),
                row.get("TowPilot"),
            )
            execute_cursor_query(cursor, insert_members, values)
        conn.commit()
        logging.info("Members table loaded")

        logging.info("Loading table membership_types...")
        execute_cursor_query(cursor, "DELETE FROM membership_types")
        insert_types = (
            "INSERT INTO membership_types (member_type, explanation, bss_fee, gfa, caravanfee, airconfee) "
            "VALUES (%s, %s, %s, %s, %s, %s)"
        )
        for row in reader.rows("Membership types"):
            execute_cursor_query(
                cursor,
                insert_types,
                (
                    row.get("Member Type"),
                    row.get("Explanation"),
                    row.get("BSS_Fee"),
                    row.get("GFA"),
                    row.get("CaravanFee"),
                    row.get("AirConFee"),
                ),
            )
        conn.commit()
        logging.info("Membership types table loaded")

        logging.info("Loading table flight_log...")
        execute_cursor_query(cursor, "DELETE FROM flight_log")
        insert_flight = (
            "INSERT INTO flight_log (flight_date, flight_number, glider_registration, pilot_in_command, second_pilot, "
            "flight_type, tug_registration, tug_pilot, time_off, tug_down, glider_down, tow_height, flight_cost, "
            "member_code_1, member_code_2, airfield) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
        )
        for row in reader.rows("Flight log"):
            flight_number = row.get("Flight Number")
            if not flight_number:
                continue
            p1 = lookup_member_id(row.get("Pilot in Charge"), "P1", members)
            p2 = lookup_member_id(row.get("2nd Pilot"), "P2", members)
            tow_pilot = lookup_member_id(row.get("Tug Pilot"), "Tugpilot", members)
            flight_cost = row.get("Flight Cost") or None
            execute_cursor_query(
                cursor,
                insert_flight,
                (
                    row.get("Flight Date"),
                    flight_number,
                    row.get("Glider Registration"),
                    p1,
                    p2,
                    row.get("Type of Flight"),
                    row.get("Tug Registration"),
                    tow_pilot,
                    row.get("Time Off"),
                    row.get("Tug Down"),
                    row.get("Glider Down"),
                    row.get("Tow Height"),
                    flight_cost,
                    p1,
                    p2,
                    row.get("Airfield"),
                ),
            )
        conn.commit()
        logging.info("Flight log table loaded")

        logging.info("Loading table member_transactions...")
        execute_cursor_query(cursor, "DELETE FROM member_transactions")
        insert_transactions = (
            "INSERT INTO member_transactions (member_id, date, type, sequence_number, transaction, ref_no, origin, amount, comment) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
        )
        for row in reader.rows("Member transactions"):
            amount = row.get("Amount") or None
            execute_cursor_query(
                cursor,
                insert_transactions,
                (
                    lookup_member_id(row.get("Member Code"), "Transaction", members),
                    row.get("Date"),
                    row.get("Type"),
                    row.get("Sequence Number"),
                    row.get("Transaction"),
                    row.get("Ref No"),
                    row.get("Origin"),
                    amount,
                    row.get("Comment"),
                ),
            )
        conn.commit()
        logging.info("Member transactions table loaded")

        logging.info("Loading table gliders...")
        execute_cursor_query(cursor, "DELETE FROM gliders")
        insert_gliders = (
            "INSERT INTO gliders (registration, model, seats, club_aircraft) VALUES (%s, %s, %s, %s)"
        )
        for row in reader.rows("Glider List"):
            execute_cursor_query(
                cursor,
                insert_gliders,
                (
                    row.get("Glider registration"),
                    row.get("Model"),
                    row.get("Number of seats"),
                    row.get("Club aircraft"),
                ),
            )
        conn.commit()
        logging.info("Gliders table loaded")

        logging.info("Loading table tugs...")
        execute_cursor_query(cursor, "DELETE FROM tugs")
        insert_tugs = "INSERT INTO tugs (registration, model, rate) VALUES (%s, %s, %s)"
        for row in reader.rows("Tug List"):
            execute_cursor_query(
                cursor,
                insert_tugs,
                (row.get("Tug reg"), row.get("Type"), row.get("Charge")),
            )
        conn.commit()
        logging.info("Tugs table loaded")
    finally:
        reader.close()


def sql_identifier(value: str) -> str:
    safe = value.replace("`", "``")
    return f"`{safe}`"


def sql_literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float, Decimal)):
        return str(value)
    if isinstance(value, (date, datetime, time)):
        return f"'{value}'"
    if isinstance(value, bytes):
        return "0x" + value.hex()
    text = str(value)
    text = text.replace("\\", "\\\\").replace("'", "''")
    return f"'{text}'"


def dump_database_to_sql_file(conn, db_name: str, output_file: Path) -> None:
    cursor = conn.cursor()
    tables: List[str] = []
    cursor.execute("SHOW TABLES")
    for row in cursor:
        tables.append(row[0] if isinstance(row, (list, tuple)) else list(row.values())[0])

    with output_file.open("w", encoding="utf-8") as handle:
        handle.write(f"DROP DATABASE IF EXISTS {sql_identifier(db_name)};\n")
        handle.write(f"CREATE DATABASE IF NOT EXISTS {sql_identifier(db_name)};\n")
        handle.write(f"USE {sql_identifier(db_name)};\n\n")

        for table in tables:
            handle.write(f"DROP TABLE IF EXISTS {sql_identifier(table)};\n")
            cursor.execute(f"SHOW CREATE TABLE {sql_identifier(table)}")
            create_row = cursor.fetchone()
            create_stmt = create_row[1] if isinstance(create_row, (list, tuple)) else list(create_row.values())[1]
            create_stmt = re.sub(r"DEFINER=`[^`]+`@`[^`]+`", "", create_stmt, flags=re.IGNORECASE)
            handle.write(create_stmt + ";\n\n")

            cursor.execute(f"SELECT * FROM {sql_identifier(table)}")
            columns = [desc[0] for desc in cursor.description]
            rows = cursor.fetchmany(500)
            while rows:
                values_sql = []
                for row in rows:
                    if isinstance(row, dict):
                        row_values = [sql_literal(row[col]) for col in columns]
                    else:
                        row_values = [sql_literal(value) for value in row]
                    values_sql.append(f"({', '.join(row_values)})")
                handle.write(
                    f"INSERT INTO {sql_identifier(table)} ({', '.join(sql_identifier(c) for c in columns)}) VALUES\n"
                )
                handle.write(",\n".join(values_sql) + ";\n")
                rows = cursor.fetchmany(500)
            handle.write("\n")


def compress_file(input_file: Path, output_file: Path) -> None:
    with input_file.open("rb") as src, gzip.open(output_file, "wb", compresslevel=9) as dest:
        dest.writelines(src)


def upload_file_to_remote(local_path: Path, remote_path: str, ssh_host: str, ssh_user: str, ssh_key: str) -> None:
    if paramiko is None:
        raise RuntimeError("Install paramiko to use SSH/SFTP operations")

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(hostname=ssh_host, username=ssh_user, key_filename=ssh_key)
    try:
        with ssh.open_sftp() as sftp:
            sftp.put(str(local_path), remote_path)
    finally:
        ssh.close()


def run_remote_command(ssh_host: str, ssh_user: str, ssh_key: str, command: str) -> None:
    if paramiko is None:
        raise RuntimeError("Install paramiko to use SSH/SFTP operations")

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(hostname=ssh_host, username=ssh_user, key_filename=ssh_key)
    try:
        stdin, stdout, stderr = ssh.exec_command(command)
        exit_status = stdout.channel.recv_exit_status()
        stdout_text = stdout.read().decode("utf-8", errors="ignore")
        stderr_text = stderr.read().decode("utf-8", errors="ignore")
        if stdout_text:
            logging.info(stdout_text.strip())
        if stderr_text:
            logging.warning(stderr_text.strip())
        if exit_status != 0:
            raise RuntimeError(f"Remote command failed with exit code {exit_status}")
    finally:
        ssh.close()


def verify_accdb_file(accdb_path: Path) -> None:
    if not accdb_path.exists():
        raise FileNotFoundError(accdb_path)

    reader = AccessReader(accdb_path)
    try:
        tables = reader.table_names()
        for table in REQUIRED_ACCESS_TABLES:
            if table not in tables:
                logging.warning("WARNING: %s table missing", table)
            else:
                count = sum(1 for _ in reader.rows(table))
                if count < 2:
                    logging.warning("WARNING: %s table has %d rows", table, count)
    finally:
        reader.close()


def main() -> None:
    env = require_env_vars()
    resolve_hostname(env["SSHHOST"])
    resolve_hostname(env["MAILHOST"])

    fetch_email_attachments(env["MAILHOST"], env["MAILUSER"], env["MAILPASS"])

    zip_files = find_zip_files()
    if not zip_files:
        logging.info("No %s files found, exiting", ZIP_PATTERN)
        return

    extract_zip_files(zip_files)
    accdb_path = Path(ACCESS_FILE_NAME)
    if not accdb_path.exists():
        logging.error("ACCDB file %s not found", ACCESS_FILE_NAME)
        raise SystemExit(1)

    verify_accdb_file(accdb_path)

    conn = create_mysql_connection(
        user=env["DBUSER"],
        password=env["DBPASS"],
        database=env["DBNAME"],
        host="127.0.0.1",
    )
    try:
        import_accdb_to_mysql(conn, accdb_path)
        dump_file = Path(LOCAL_DUMP_NAME)
        dump_database_to_sql_file(conn, env["DBNAME"], dump_file)
    finally:
        conn.close()

    compress_file(Path(LOCAL_DUMP_NAME), Path(LOCAL_GZIP_NAME))
    upload_file_to_remote(
        Path(LOCAL_GZIP_NAME), REMOTE_DUMP_PATH, env["SSHHOST"], env["SSHUSER"], env["SSHKEY"]
    )
    run_remote_command(env["SSHHOST"], env["SSHUSER"], env["SSHKEY"], REMOTE_MYSQL_COMMAND)
    logging.info("Completed successfully")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        logging.error("%s", exc)
        sys.exit(1)

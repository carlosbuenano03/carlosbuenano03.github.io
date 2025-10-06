#!/usr/bin/env python3
"""
User Management CLI with SQLite persistence.

- Single-table schema: users(id, login_id, joining_date, requires_equipment, status)
- Full CRUD via interactive menu

Run: python user_cli.py
"""
from __future__ import annotations

import sqlite3
from sqlite3 import Connection
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List, Tuple
import os
import sys

DB_PATH = os.path.join(os.path.dirname(__file__), "users.db")
ALLOWED_STATUSES = {"active", "inactive", "pending"}


@dataclass
class User:
    id: Optional[int]
    login_id: str
    joining_date: str  # stored as YYYY-MM-DD
    requires_equipment: bool
    status: str


# ----------------------------
# Database helpers
# ----------------------------

def get_connection() -> Connection:
    """Create and return a SQLite connection. Ensures foreign keys and journal mode."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    # WAL improves reliability for concurrent reads; harmless for CLI
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db() -> None:
    """Initialize the database schema if not present."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                login_id TEXT NOT NULL UNIQUE,
                joining_date TEXT NOT NULL,
                requires_equipment INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('active','inactive','pending'))
            );
            """
        )
        conn.commit()


# ----------------------------
# Validation helpers
# ----------------------------

def validate_login_id(login_id: str) -> str:
    login_id = (login_id or "").strip()
    if not login_id:
        raise ValueError("login_id cannot be empty")
    return login_id


def validate_date(date_str: str) -> str:
    date_str = (date_str or "").strip()
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.strftime("%Y-%m-%d")
    except ValueError as e:
        raise ValueError("joining_date must be in YYYY-MM-DD format") from e


def parse_yes_no(value: str) -> bool:
    value = (value or "").strip().lower()
    if value in {"y", "yes", "true", "t", "1"}:
        return True
    if value in {"n", "no", "false", "f", "0"}:
        return False
    raise ValueError("requires_equipment must be yes or no")


def validate_status(status: str) -> str:
    status = (status or "").strip().lower()
    if status not in ALLOWED_STATUSES:
        raise ValueError("status must be one of: active, inactive, pending")
    return status


# ----------------------------
# CRUD operations
# ----------------------------

def add_user(user: User) -> None:
    with get_connection() as conn:
        try:
            conn.execute(
                """
                INSERT INTO users (login_id, joining_date, requires_equipment, status)
                VALUES (?, ?, ?, ?)
                """,
                (
                    user.login_id,
                    user.joining_date,
                    1 if user.requires_equipment else 0,
                    user.status,
                ),
            )
            conn.commit()
        except sqlite3.IntegrityError as e:
            # Unique or CHECK constraint failures
            if "UNIQUE" in str(e).upper():
                raise ValueError(f"A user with login_id '{user.login_id}' already exists") from e
            raise


def fetch_all_users() -> List[User]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, login_id, joining_date, requires_equipment, status FROM users ORDER BY id ASC"
        ).fetchall()
        users: List[User] = []
        for row in rows:
            users.append(
                User(
                    id=row["id"],
                    login_id=row["login_id"],
                    joining_date=row["joining_date"],
                    requires_equipment=bool(row["requires_equipment"]),
                    status=row["status"],
                )
            )
        return users


def fetch_user_by_login_id(login_id: str) -> Optional[User]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, login_id, joining_date, requires_equipment, status FROM users WHERE login_id = ?",
            (login_id,),
        ).fetchone()
        if not row:
            return None
        return User(
            id=row["id"],
            login_id=row["login_id"],
            joining_date=row["joining_date"],
            requires_equipment=bool(row["requires_equipment"]),
            status=row["status"],
        )


def update_user(existing_login_id: str, new_values: User) -> bool:
    """Update a user identified by existing_login_id. Returns True if updated, False if not found."""
    with get_connection() as conn:
        cur = conn.execute(
            "SELECT id FROM users WHERE login_id = ?",
            (existing_login_id,),
        )
        row = cur.fetchone()
        if not row:
            return False
        try:
            conn.execute(
                """
                UPDATE users
                SET login_id = ?, joining_date = ?, requires_equipment = ?, status = ?
                WHERE id = ?
                """,
                (
                    new_values.login_id,
                    new_values.joining_date,
                    1 if new_values.requires_equipment else 0,
                    new_values.status,
                    row["id"],
                ),
            )
            conn.commit()
            return True
        except sqlite3.IntegrityError as e:
            if "UNIQUE" in str(e).upper():
                raise ValueError(
                    f"A user with login_id '{new_values.login_id}' already exists"
                ) from e
            raise


def delete_user_by_login_id(login_id: str) -> bool:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM users WHERE login_id = ?", (login_id,))
        conn.commit()
        return cur.rowcount > 0


# ----------------------------
# Presentation helpers
# ----------------------------

def format_bool(value: bool) -> str:
    return "Yes" if value else "No"


def print_users_table(users: List[User]) -> None:
    if not users:
        print("No users found.")
        return

    headers = ["ID", "Login ID", "Joining Date", "Requires Equipment", "Status"]
    rows: List[Tuple[str, str, str, str, str]] = []
    for u in users:
        rows.append(
            (
                str(u.id) if u.id is not None else "",
                u.login_id,
                u.joining_date,
                format_bool(u.requires_equipment),
                u.status,
            )
        )

    # Compute column widths
    col_widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            col_widths[i] = max(col_widths[i], len(cell))

    def fmt_row(values: Tuple[str, ...]) -> str:
        return "  ".join(value.ljust(col_widths[i]) for i, value in enumerate(values))

    print(fmt_row(tuple(headers)))
    print("  ".join("-" * w for w in col_widths))
    for r in rows:
        print(fmt_row(r))


# ----------------------------
# Interactive CLI flows
# ----------------------------

def prompt_nonempty(prompt: str) -> str:
    while True:
        value = input(prompt).strip()
        if value:
            return value
        print("Input cannot be empty. Please try again.")


def prompt_add_user() -> None:
    print("\nAdd New User")
    print("-----------")
    try:
        login_id = validate_login_id(prompt_nonempty("Login ID: "))
        joining_date = validate_date(prompt_nonempty("Joining Date (YYYY-MM-DD): "))
        req_input = prompt_nonempty("Requires Equipment? (yes/no): ")
        requires_equipment = parse_yes_no(req_input)
        status = validate_status(prompt_nonempty("Status (active/inactive/pending): "))

        add_user(
            User(
                id=None,
                login_id=login_id,
                joining_date=joining_date,
                requires_equipment=requires_equipment,
                status=status,
            )
        )
        print("User added successfully.")
    except ValueError as e:
        print(f"Error: {e}")


def prompt_view_users() -> None:
    print("\nAll Users")
    print("---------")
    users = fetch_all_users()
    print_users_table(users)


def prompt_update_user() -> None:
    print("\nUpdate User")
    print("-----------")
    target_login = input("Enter the login ID of the user to update: ").strip()
    if not target_login:
        print("login_id is required.")
        return

    user = fetch_user_by_login_id(target_login)
    if not user:
        print(f"No user found with login_id '{target_login}'.")
        return

    print("\nCurrent details:")
    print_users_table([user])

    print("\nEnter new values (press Enter to keep current value)")
    new_login = input(f"Login ID [{user.login_id}]: ").strip() or user.login_id
    new_joining_date = input(f"Joining Date [{user.joining_date}] (YYYY-MM-DD): ").strip() or user.joining_date
    new_requires_equipment_in = input(
        f"Requires Equipment [{format_bool(user.requires_equipment)}] (yes/no): "
    ).strip()
    new_status = input(f"Status [{user.status}] (active/inactive/pending): ").strip() or user.status

    try:
        # Validate each field (only parse yes/no if provided)
        new_login = validate_login_id(new_login)
        new_joining_date = validate_date(new_joining_date)
        if new_requires_equipment_in:
            new_requires_equipment = parse_yes_no(new_requires_equipment_in)
        else:
            new_requires_equipment = user.requires_equipment
        new_status = validate_status(new_status)

        updated = update_user(
            existing_login_id=target_login,
            new_values=User(
                id=user.id,
                login_id=new_login,
                joining_date=new_joining_date,
                requires_equipment=new_requires_equipment,
                status=new_status,
            ),
        )
        if updated:
            print("User updated successfully.")
        else:
            print("No matching user to update.")
    except ValueError as e:
        print(f"Error: {e}")


def prompt_delete_user() -> None:
    print("\nDelete User")
    print("-----------")
    target_login = input("Enter the login ID of the user to delete: ").strip()
    if not target_login:
        print("login_id is required.")
        return

    user = fetch_user_by_login_id(target_login)
    if not user:
        print(f"No user found with login_id '{target_login}'.")
        return

    print("\nUser to be deleted:")
    print_users_table([user])
    confirm = input("Are you sure you want to delete this user? (y/n): ").strip().lower()
    if confirm not in {"y", "yes"}:
        print("Deletion cancelled.")
        return

    deleted = delete_user_by_login_id(target_login)
    if deleted:
        print("User deleted successfully.")
    else:
        print("No matching user to delete.")


# ----------------------------
# Main menu
# ----------------------------

def print_menu() -> None:
    print("\nUser Management System")
    print("---------------------")
    print("1. Add New User")
    print("2. View All Users")
    print("3. Update User")
    print("4. Delete User")
    print("5. Exit")


def main(argv: List[str]) -> int:
    init_db()

    while True:
        print_menu()
        choice = input("Select an option (1-5): ").strip()

        if choice == "1":
            prompt_add_user()
        elif choice == "2":
            prompt_view_users()
        elif choice == "3":
            prompt_update_user()
        elif choice == "4":
            prompt_delete_user()
        elif choice == "5":
            print("Goodbye!")
            return 0
        else:
            print("Invalid option. Please choose a number from 1 to 5.")


if __name__ == "__main__":
    sys.exit(main(sys.argv))

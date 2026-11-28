import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any


DB_PATH = Path(__file__).with_name("bot.db")


def now_iso() -> str:
    return datetime.utcnow().isoformat(timespec="seconds")


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    with get_connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                chat_id TEXT NOT NULL UNIQUE,
                invite_link TEXT NOT NULL DEFAULT '',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT NOT NULL DEFAULT '',
                first_name TEXT NOT NULL DEFAULT '',
                tiktok_username TEXT NOT NULL DEFAULT '',
                channel_id INTEGER,
                referrer_id INTEGER,
                is_banned INTEGER NOT NULL DEFAULT 0,
                ban_reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (channel_id) REFERENCES channels(id),
                FOREIGN KEY (referrer_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS wallets (
                user_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                balance INTEGER NOT NULL DEFAULT 0,
                streak INTEGER NOT NULL DEFAULT 0,
                last_bonus_date TEXT,
                last_subscribed_at TEXT,
                unsubscribed_since TEXT,
                donation_total INTEGER NOT NULL DEFAULT 0,
                rating_hidden INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, channel_id),
                FOREIGN KEY (user_id) REFERENCES users(user_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (channel_id) REFERENCES channels(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS point_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                kind TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (channel_id) REFERENCES channels(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS donations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (channel_id) REFERENCES channels(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS referrals (
                referred_id INTEGER PRIMARY KEY,
                referrer_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (referred_id) REFERENCES users(user_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (referrer_id) REFERENCES users(user_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (channel_id) REFERENCES channels(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS referral_daily_rewards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id INTEGER NOT NULL,
                referred_id INTEGER NOT NULL,
                reward_date TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(referrer_id, referred_id, reward_date),
                FOREIGN KEY (referrer_id) REFERENCES users(user_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (referred_id) REFERENCES users(user_id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                reward INTEGER NOT NULL,
                mode TEXT NOT NULL CHECK(mode IN ('once', 'daily')),
                min_subscription_days INTEGER NOT NULL DEFAULT 0,
                revoke_on_unsubscribe INTEGER NOT NULL DEFAULT 0,
                notify_users INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                FOREIGN KEY (channel_id) REFERENCES channels(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS task_claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                first_claim_date TEXT NOT NULL,
                last_claim_date TEXT NOT NULL,
                total_awarded INTEGER NOT NULL DEFAULT 0,
                revoked INTEGER NOT NULL DEFAULT 0,
                UNIQUE(task_id, user_id),
                FOREIGN KEY (task_id) REFERENCES tasks(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS wheels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                min_bet INTEGER NOT NULL DEFAULT 1,
                max_bet INTEGER NOT NULL DEFAULT 1000,
                outcomes_json TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS wheel_spins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                wheel_id INTEGER NOT NULL,
                bet INTEGER NOT NULL,
                reward INTEGER NOT NULL,
                multiplier INTEGER NOT NULL,
                spin_date TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (channel_id) REFERENCES channels(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (wheel_id) REFERENCES wheels(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS house_pools (
                channel_id INTEGER NOT NULL,
                pool_date TEXT NOT NULL,
                amount INTEGER NOT NULL DEFAULT 0,
                settled INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(channel_id, pool_date),
                FOREIGN KEY (channel_id) REFERENCES channels(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS admin_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_users_channel
            ON users(channel_id);

            CREATE INDEX IF NOT EXISTS idx_wallets_channel
            ON wallets(channel_id);

            CREATE INDEX IF NOT EXISTS idx_tasks_channel
            ON tasks(channel_id);
            """
        )

        wheel_count = connection.execute(
            "SELECT COUNT(*) AS total FROM wheels"
        ).fetchone()["total"]

        if wheel_count == 0:
            default_wheels = [
                (
                    "🎡 Классическое колесо",
                    "Сбалансированное колесо с небольшим преимуществом бота.",
                    1,
                    1000,
                    [
                        {"multiplier": 0, "weight": 46, "label": "Проигрыш"},
                        {"multiplier": 1, "weight": 25, "label": "Возврат ставки"},
                        {"multiplier": 2, "weight": 24, "label": "Удвоение"},
                        {"multiplier": 4, "weight": 5, "label": "Большой выигрыш"},
                    ],
                ),
                (
                    "🔥 Рискованное колесо",
                    "Большие выигрыши, но чаще проигрыш.",
                    1,
                    5000,
                    [
                        {"multiplier": 0, "weight": 58, "label": "Проигрыш"},
                        {"multiplier": 1, "weight": 15, "label": "Возврат ставки"},
                        {"multiplier": 2, "weight": 20, "label": "Удвоение"},
                        {"multiplier": 5, "weight": 7, "label": "Джекпот"},
                    ],
                ),
                (
                    "💎 Осторожное колесо",
                    "Небольшие выигрыши и более мягкие потери.",
                    1,
                    300,
                    [
                        {"multiplier": 45, "weight": 45, "label": "Проигрыш"},
                        {"multiplier": 1, "weight": 25, "label": "Возврат ставки"},
                        {"multiplier": 2, "weight": 25, "label": "Удвоение"},
                        {"multiplier": 3, "weight": 5, "label": "Тройной выигрыш"},
                    ],
                ),
            ]

            for name, description, min_bet, max_bet, outcomes in default_wheels:
                connection.execute(
                    """
                    INSERT INTO wheels (
                        name,
                        description,
                        min_bet,
                        max_bet,
                        outcomes_json,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        name,
                        description,
                        min_bet,
                        max_bet,
                        json.dumps(outcomes, ensure_ascii=False),
                        now_iso(),
                    ),
                )


def register_user(
    user_id: int,
    username: str,
    first_name: str,
) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO users (
                user_id,
                username,
                first_name,
                created_at
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name
            """,
            (
                user_id,
                username or "",
                first_name or "",
                now_iso(),
            ),
        )


def get_user(user_id: int) -> sqlite3.Row | None:
    with get_connection() as connection:
        return connection.execute(
            "SELECT * FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()


def set_tiktok_username(user_id: int, value: str) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            UPDATE users
            SET tiktok_username = ?
            WHERE user_id = ?
            """,
            (value, user_id),
        )


def attach_referrer(
    referred_id: int,
    referrer_id: int,
    channel_id: int,
) -> bool:
    if referred_id == referrer_id:
        return False

    with get_connection() as connection:
        user = connection.execute(
            """
            SELECT referrer_id
            FROM users
            WHERE user_id = ?
            """,
            (referred_id,),
        ).fetchone()

        if user is None or user["referrer_id"] is not None:
            return False

        referrer = connection.execute(
            """
            SELECT user_id
            FROM users
            WHERE user_id = ?
            """,
            (referrer_id,),
        ).fetchone()

        if referrer is None:
            return False

        connection.execute(
            """
            UPDATE users
            SET referrer_id = ?
            WHERE user_id = ?
            """,
            (referrer_id, referred_id),
        )

        connection.execute(
            """
            INSERT OR IGNORE INTO referrals (
                referred_id,
                referrer_id,
                channel_id,
                created_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                referred_id,
                referrer_id,
                channel_id,
                now_iso(),
            ),
        )

        return True


def get_channels(active_only: bool = True) -> list[sqlite3.Row]:
    query = """
        SELECT *
        FROM channels
    """

    if active_only:
        query += " WHERE is_active = 1"

    query += " ORDER BY id"

    with get_connection() as connection:
        return connection.execute(query).fetchall()


def get_channel(channel_id: int) -> sqlite3.Row | None:
    with get_connection() as connection:
        return connection.execute(
            "SELECT * FROM channels WHERE id = ?",
            (channel_id,),
        ).fetchone()


def create_channel(
    title: str,
    chat_id: str,
    invite_link: str,
) -> int | None:
    try:
        with get_connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO channels (
                    title,
                    chat_id,
                    invite_link,
                    created_at
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    title,
                    chat_id,
                    invite_link,
                    now_iso(),
                ),
            )
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError:
        return None


def deactivate_channel(channel_id: int) -> bool:
    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE channels
            SET is_active = 0
            WHERE id = ?
            """,
            (channel_id,),
        )
        return cursor.rowcount > 0


def assign_channel(user_id: int, channel_id: int) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            UPDATE users
            SET channel_id = ?
            WHERE user_id = ?
            """,
            (channel_id, user_id),
        )

        connection.execute(
            """
            INSERT OR IGNORE INTO wallets (
                user_id,
                channel_id
            )
            VALUES (?, ?)
            """,
            (
                user_id,
                channel_id,
            ),
        )


def get_user_channel(user_id: int) -> sqlite3.Row | None:
    with get_connection() as connection:
        return connection.execute(
            """
            SELECT
                u.*,
                c.title AS channel_title,
                c.chat_id AS channel_chat_id,
                c.invite_link AS channel_invite_link,
                c.is_active AS channel_is_active
            FROM users u
            LEFT JOIN channels c ON c.id = u.channel_id
            WHERE u.user_id = ?
            """,
            (user_id,),
        ).fetchone()


def get_wallet(
    user_id: int,
    channel_id: int,
) -> sqlite3.Row | None:
    with get_connection() as connection:
        return connection.execute(
            """
            SELECT *
            FROM wallets
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                user_id,
                channel_id,
            ),
        ).fetchone()


def set_subscription_status(
    user_id: int,
    channel_id: int,
    subscribed: bool,
) -> None:
    with get_connection() as connection:
        if subscribed:
            connection.execute(
                """
                UPDATE wallets
                SET last_subscribed_at = ?,
                    unsubscribed_since = NULL
                WHERE user_id = ?
                  AND channel_id = ?
                """,
                (
                    now_iso(),
                    user_id,
                    channel_id,
                ),
            )
        else:
            connection.execute(
                """
                UPDATE wallets
                SET unsubscribed_since =
                    COALESCE(unsubscribed_since, ?)
                WHERE user_id = ?
                  AND channel_id = ?
                """,
                (
                    now_iso(),
                    user_id,
                    channel_id,
                ),
            )


def reset_streak(
    user_id: int,
    channel_id: int,
) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            UPDATE wallets
            SET streak = 0,
                last_bonus_date = NULL
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                user_id,
                channel_id,
            ),
        )


def add_points(
    user_id: int,
    channel_id: int,
    amount: int,
    kind: str,
    description: str = "",
) -> bool:
    with get_connection() as connection:
        wallet = connection.execute(
            """
            SELECT balance
            FROM wallets
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                user_id,
                channel_id,
            ),
        ).fetchone()

        if wallet is None:
            return False

        new_balance = max(0, int(wallet["balance"]) + amount)
        actual_change = new_balance - int(wallet["balance"])

        connection.execute(
            """
            UPDATE wallets
            SET balance = ?
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                new_balance,
                user_id,
                channel_id,
            ),
        )

        if actual_change != 0:
            connection.execute(
                """
                INSERT INTO point_ledger (
                    user_id,
                    channel_id,
                    amount,
                    kind,
                    description,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    channel_id,
                    actual_change,
                    kind,
                    description,
                    now_iso(),
                ),
            )

        return True


def claim_daily_bonus(
    user_id: int,
    channel_id: int,
    today: str,
    reward: int,
) -> dict[str, Any]:
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        wallet = connection.execute(
            """
            SELECT *
            FROM wallets
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                user_id,
                channel_id,
            ),
        ).fetchone()

        if wallet is None:
            connection.rollback()
            return {"ok": False, "reason": "wallet_not_found"}

        if wallet["last_bonus_date"] == today:
            connection.rollback()
            return {
                "ok": False,
                "reason": "already_claimed",
                "streak": wallet["streak"],
                "balance": wallet["balance"],
            }

        new_streak = int(wallet["streak"]) + 1
        new_balance = int(wallet["balance"]) + reward

        connection.execute(
            """
            UPDATE wallets
            SET balance = ?,
                streak = ?,
                last_bonus_date = ?
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                new_balance,
                new_streak,
                today,
                user_id,
                channel_id,
            ),
        )

        connection.execute(
            """
            INSERT INTO point_ledger (
                user_id,
                channel_id,
                amount,
                kind,
                description,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                channel_id,
                reward,
                "daily_bonus",
                f"Ежедневный бонус за день {new_streak}",
                now_iso(),
            ),
        )

        return {
            "ok": True,
            "reward": reward,
            "streak": new_streak,
            "balance": new_balance,
        }


def create_task(
    channel_id: int,
    title: str,
    description: str,
    reward: int,
    mode: str,
    min_subscription_days: int,
    revoke_on_unsubscribe: bool,
    notify_users: bool,
) -> int:
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO tasks (
                channel_id,
                title,
                description,
                reward,
                mode,
                min_subscription_days,
                revoke_on_unsubscribe,
                notify_users,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                channel_id,
                title,
                description,
                reward,
                mode,
                min_subscription_days,
                int(revoke_on_unsubscribe),
                int(notify_users),
                now_iso(),
            ),
        )

        return int(cursor.lastrowid)


def get_tasks(channel_id: int) -> list[sqlite3.Row]:
    with get_connection() as connection:
        return connection.execute(
            """
            SELECT *
            FROM tasks
            WHERE channel_id = ?
              AND is_active = 1
            ORDER BY id DESC
            """,
            (channel_id,),
        ).fetchall()


def get_task(task_id: int) -> sqlite3.Row | None:
    with get_connection() as connection:
        return connection.execute(
            """
            SELECT *
            FROM tasks
            WHERE id = ?
            """,
            (task_id,),
        ).fetchone()


def claim_task(
    user_id: int,
    task_id: int,
    today: str,
) -> dict[str, Any]:
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        task = connection.execute(
            """
            SELECT *
            FROM tasks
            WHERE id = ?
              AND is_active = 1
            """,
            (task_id,),
        ).fetchone()

        if task is None:
            connection.rollback()
            return {"ok": False, "reason": "not_found"}

        wallet = connection.execute(
            """
            SELECT *
            FROM wallets
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                user_id,
                task["channel_id"],
            ),
        ).fetchone()

        if wallet is None:
            connection.rollback()
            return {"ok": False, "reason": "wallet_not_found"}

        claim = connection.execute(
            """
            SELECT *
            FROM task_claims
            WHERE task_id = ?
              AND user_id = ?
            """,
            (
                task_id,
                user_id,
            ),
        ).fetchone()

        if claim is not None and task["mode"] == "once":
            connection.rollback()
            return {"ok": False, "reason": "already_claimed"}

        if (
            claim is not None
            and task["mode"] == "daily"
            and claim["last_claim_date"] == today
        ):
            connection.rollback()
            return {"ok": False, "reason": "already_claimed"}

        if claim is None:
            connection.execute(
                """
                INSERT INTO task_claims (
                    task_id,
                    user_id,
                    first_claim_date,
                    last_claim_date,
                    total_awarded
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    user_id,
                    today,
                    today,
                    task["reward"],
                ),
            )
        else:
            connection.execute(
                """
                UPDATE task_claims
                SET last_claim_date = ?,
                    total_awarded = total_awarded + ?,
                    revoked = 0
                WHERE task_id = ?
                  AND user_id = ?
                """,
                (
                    today,
                    task["reward"],
                    task_id,
                    user_id,
                ),
            )

        new_balance = int(wallet["balance"]) + int(task["reward"])

        connection.execute(
            """
            UPDATE wallets
            SET balance = ?
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                new_balance,
                user_id,
                task["channel_id"],
            ),
        )

        connection.execute(
            """
            INSERT INTO point_ledger (
                user_id,
                channel_id,
                amount,
                kind,
                description,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                task["channel_id"],
                task["reward"],
                "task",
                task["title"],
                now_iso(),
            ),
        )

        return {
            "ok": True,
            "reward": int(task["reward"]),
            "balance": new_balance,
        }


def get_users_in_channel(channel_id: int) -> list[sqlite3.Row]:
    with get_connection() as connection:
        return connection.execute(
            """
            SELECT *
            FROM users
            WHERE channel_id = ?
              AND is_banned = 0
            ORDER BY user_id
            """,
            (channel_id,),
        ).fetchall()


def get_wheels() -> list[sqlite3.Row]:
    with get_connection() as connection:
        return connection.execute(
            """
            SELECT *
            FROM wheels
            WHERE is_active = 1
            ORDER BY id
            """
        ).fetchall()


def get_wheel(wheel_id: int) -> sqlite3.Row | None:
    with get_connection() as connection:
        return connection.execute(
            """
            SELECT *
            FROM wheels
            WHERE id = ?
              AND is_active = 1
            """,
            (wheel_id,),
        ).fetchone()


def spin_wheel(
    user_id: int,
    channel_id: int,
    wheel_id: int,
    bet: int,
    reward: int,
    multiplier: int,
    spin_date: str,
) -> bool:
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        wallet = connection.execute(
            """
            SELECT balance
            FROM wallets
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                user_id,
                channel_id,
            ),
        ).fetchone()

        if wallet is None or int(wallet["balance"]) < bet:
            connection.rollback()
            return False

        new_balance = int(wallet["balance"]) - bet + reward

        connection.execute(
            """
            UPDATE wallets
            SET balance = ?
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                new_balance,
                user_id,
                channel_id,
            ),
        )

        connection.execute(
            """
            INSERT INTO wheel_spins (
                user_id,
                channel_id,
                wheel_id,
                bet,
                reward,
                multiplier,
                spin_date,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                channel_id,
                wheel_id,
                bet,
                reward,
                multiplier,
                spin_date,
                now_iso(),
            ),
        )

        net_to_house = bet - reward

        connection.execute(
            """
            INSERT INTO house_pools (
                channel_id,
                pool_date,
                amount
            )
            VALUES (?, ?, ?)
            ON CONFLICT(channel_id, pool_date)
            DO UPDATE SET amount = amount + excluded.amount
            """,
            (
                channel_id,
                spin_date,
                net_to_house,
            ),
        )

        connection.execute(
            """
            INSERT INTO point_ledger (
                user_id,
                channel_id,
                amount,
                kind,
                description,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                channel_id,
                reward - bet,
                "wheel",
                f"Колесо {wheel_id}",
                now_iso(),
            ),
        )

        return True


def get_pool(channel_id: int, pool_date: str) -> int:
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT amount
            FROM house_pools
            WHERE channel_id = ?
              AND pool_date = ?
            """,
            (
                channel_id,
                pool_date,
            ),
        ).fetchone()

    return int(row["amount"]) if row else 0


def get_eligible_pool_users(
    channel_id: int,
    pool_date: str,
) -> list[sqlite3.Row]:
    with get_connection() as connection:
        return connection.execute(
            """
            SELECT
                u.user_id,
                u.tiktok_username,
                w.balance,
                w.streak,
                w.unsubscribed_since
            FROM users u
            INNER JOIN wallets w
                ON w.user_id = u.user_id
               AND w.channel_id = u.channel_id
            WHERE u.channel_id = ?
              AND u.is_banned = 0
              AND w.last_bonus_date = ?
              AND w.streak >= 2
              AND w.rating_hidden = 0
            """,
            (
                channel_id,
                pool_date,
            ),
        ).fetchall()


def settle_pool(
    channel_id: int,
    pool_date: str,
    winner_id: int | None,
    amount: int,
) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            UPDATE house_pools
            SET settled = 1
            WHERE channel_id = ?
              AND pool_date = ?
            """,
            (
                channel_id,
                pool_date,
            ),
        )

        if winner_id is not None and amount > 0:
            wallet = connection.execute(
                """
                SELECT balance
                FROM wallets
                WHERE user_id = ?
                  AND channel_id = ?
                """,
                (
                    winner_id,
                    channel_id,
                ),
            ).fetchone()

            if wallet is not None:
                connection.execute(
                    """
                    UPDATE wallets
                    SET balance = balance + ?
                    WHERE user_id = ?
                      AND channel_id = ?
                    """,
                    (
                        amount,
                        winner_id,
                        channel_id,
                    ),
                )

                connection.execute(
                    """
                    INSERT INTO point_ledger (
                        user_id,
                        channel_id,
                        amount,
                        kind,
                        description,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        winner_id,
                        channel_id,
                        amount,
                        "pool_reward",
                        "Награда из дневного пула проигрышей",
                        now_iso(),
                    ),
                )


def reward_referrer_for_daily(
    referred_id: int,
    reward_date: str,
) -> bool:
    with get_connection() as connection:
        referral = connection.execute(
            """
            SELECT *
            FROM referrals
            WHERE referred_id = ?
            """,
            (referred_id,),
        ).fetchone()

        if referral is None:
            return False

        total_rewards = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM referral_daily_rewards
            WHERE referred_id = ?
            """,
            (referred_id,),
        ).fetchone()["total"]

        if int(total_rewards) >= 15:
            return False

        try:
            connection.execute(
                """
                INSERT INTO referral_daily_rewards (
                    referrer_id,
                    referred_id,
                    reward_date,
                    created_at
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    referral["referrer_id"],
                    referred_id,
                    reward_date,
                    now_iso(),
                ),
            )
        except sqlite3.IntegrityError:
            return False

        connection.execute(
            """
            UPDATE wallets
            SET balance = balance + 1
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                referral["referrer_id"],
                referral["channel_id"],
            ),
        )

        connection.execute(
            """
            INSERT INTO point_ledger (
                user_id,
                channel_id,
                amount,
                kind,
                description,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                referral["referrer_id"],
                referral["channel_id"],
                1,
                "referral_daily",
                "Реферальный бонус",
                now_iso(),
            ),
        )

        return True


def adjust_donation(
    user_id: int,
    channel_id: int,
    amount: int,
) -> bool:
    with get_connection() as connection:
        wallet = connection.execute(
            """
            SELECT donation_total
            FROM wallets
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                user_id,
                channel_id,
            ),
        ).fetchone()

        if wallet is None:
            return False

        new_total = max(0, int(wallet["donation_total"]) + amount)
        actual_change = new_total - int(wallet["donation_total"])

        connection.execute(
            """
            UPDATE wallets
            SET donation_total = ?
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                new_total,
                user_id,
                channel_id,
            ),
        )

        if actual_change > 0:
            connection.execute(
                """
                INSERT INTO donations (
                    user_id,
                    channel_id,
                    amount,
                    created_at
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    user_id,
                    channel_id,
                    actual_change,
                    now_iso(),
                ),
            )

            user = connection.execute(
                """
                SELECT referrer_id
                FROM users
                WHERE user_id = ?
                """,
                (user_id,),
            ).fetchone()

            if user and user["referrer_id"]:
                referral_points = actual_change // 2

                if referral_points > 0:
                    referrer_wallet = connection.execute(
                        """
                        SELECT channel_id
                        FROM users
                        WHERE user_id = ?
                        """,
                        (user["referrer_id"],),
                    ).fetchone()

                    if referrer_wallet and referrer_wallet["channel_id"]:
                        connection.execute(
                            """
                            UPDATE wallets
                            SET balance = balance + ?
                            WHERE user_id = ?
                              AND channel_id = ?
                            """,
                            (
                                referral_points,
                                user["referrer_id"],
                                referrer_wallet["channel_id"],
                            ),
                        )

                        connection.execute(
                            """
                            INSERT INTO point_ledger (
                                user_id,
                                channel_id,
                                amount,
                                kind,
                                description,
                                created_at
                            )
                            VALUES (?, ?, ?, ?, ?, ?)
                            """,
                            (
                                user["referrer_id"],
                                referrer_wallet["channel_id"],
                                referral_points,
                                "referral_donation",
                                "Реферальный бонус за донат",
                                now_iso(),
                            ),
                        )

        return True


def get_top20(channel_id: int) -> list[sqlite3.Row]:
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT
                u.user_id,
                u.username,
                u.first_name,
                u.tiktok_username,
                w.balance,
                w.donation_total,
                w.rating_hidden,
                w.unsubscribed_since
            FROM users u
            INNER JOIN wallets w
                ON w.user_id = u.user_id
               AND w.channel_id = ?
            WHERE u.channel_id = ?
              AND u.is_banned = 0
              AND w.rating_hidden = 0
            ORDER BY
                CASE WHEN w.donation_total > 0 THEN 0 ELSE 1 END,
                w.donation_total DESC,
                w.balance DESC,
                w.last_subscribed_at ASC
            """,
            (
                channel_id,
                channel_id,
            ),
        ).fetchall()

    paid = [row for row in rows if int(row["donation_total"]) > 0]
    free = [row for row in rows if int(row["donation_total"]) == 0]

    result = paid[:5]
    selected_ids = {int(row["user_id"]) for row in result}

    for row in free:
        if len(result) >= 20:
            break

        if int(row["user_id"]) not in selected_ids:
            result.append(row)

    if len(result) < 20:
        for row in paid[5:]:
            if len(result) >= 20:
                break

            if int(row["user_id"]) not in selected_ids:
                result.append(row)

    return result[:20]


def save_snapshot(kind: str, payload: dict[str, Any]) -> int:
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO admin_snapshots (
                kind,
                payload_json,
                created_at
            )
            VALUES (?, ?, ?)
            """,
            (
                kind,
                json.dumps(payload, ensure_ascii=False),
                now_iso(),
            ),
        )

        return int(cursor.lastrowid)


def get_last_snapshot() -> sqlite3.Row | None:
    with get_connection() as connection:
        return connection.execute(
            """
            SELECT *
            FROM admin_snapshots
            ORDER BY id DESC
            LIMIT 1
            """
        ).fetchone()


def restore_snapshot(snapshot_id: int) -> bool:
    with get_connection() as connection:
        snapshot = connection.execute(
            """
            SELECT *
            FROM admin_snapshots
            WHERE id = ?
            """,
            (snapshot_id,),
        ).fetchone()

        if snapshot is None:
            return False

        payload = json.loads(snapshot["payload_json"])

        for item in payload.get("balances", []):
            connection.execute(
                """
                UPDATE wallets
                SET balance = ?
                WHERE user_id = ?
                  AND channel_id = ?
                """,
                (
                    item["balance"],
                    item["user_id"],
                    item["channel_id"],
                ),
            )

        for item in payload.get("hidden", []):
            connection.execute(
                """
                UPDATE wallets
                SET rating_hidden = ?
                WHERE user_id = ?
                  AND channel_id = ?
                """,
                (
                    item["rating_hidden"],
                    item["user_id"],
                    item["channel_id"],
                ),
            )

        return True


def reset_top20(channel_id: int) -> int:
    rows = get_top20(channel_id)

    payload = {
        "balances": [
            {
                "user_id": int(row["user_id"]),
                "channel_id": channel_id,
                "balance": int(row["balance"]),
            }
            for row in rows
        ]
    }

    save_snapshot("reset_top20", payload)

    with get_connection() as connection:
        for row in rows:
            connection.execute(
                """
                UPDATE wallets
                SET balance = 0
                WHERE user_id = ?
                  AND channel_id = ?
                """,
                (
                    row["user_id"],
                    channel_id,
                ),
            )

    return len(rows)


def reset_one_user(
    user_id: int,
    channel_id: int,
) -> bool:
    wallet = get_wallet(user_id, channel_id)

    if wallet is None:
        return False

    save_snapshot(
        "reset_one",
        {
            "balances": [
                {
                    "user_id": user_id,
                    "channel_id": channel_id,
                    "balance": int(wallet["balance"]),
                }
            ]
        },
    )

    with get_connection() as connection:
        connection.execute(
            """
            UPDATE wallets
            SET balance = 0
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                user_id,
                channel_id,
            ),
        )

    return True


def hide_from_rating(
    user_id: int,
    channel_id: int,
) -> bool:
    wallet = get_wallet(user_id, channel_id)

    if wallet is None:
        return False

    save_snapshot(
        "hide_rating",
        {
            "hidden": [
                {
                    "user_id": user_id,
                    "channel_id": channel_id,
                    "rating_hidden": int(wallet["rating_hidden"]),
                }
            ]
        },
    )

    with get_connection() as connection:
        connection.execute(
            """
            UPDATE wallets
            SET rating_hidden = 1
            WHERE user_id = ?
              AND channel_id = ?
            """,
            (
                user_id,
                channel_id,
            ),
        )

    return True


def get_statistics(channel_id: int | None = None) -> dict[str, int]:
    with get_connection() as connection:
        channel_where = ""
        params: tuple[Any, ...] = ()

        if channel_id is not None:
            channel_where = " WHERE channel_id = ? "
            params = (channel_id,)

        users = connection.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM users
            {"WHERE channel_id = ?" if channel_id is not None else ""}
            """,
            params,
        ).fetchone()["total"]

        points = connection.execute(
            f"""
            SELECT COALESCE(SUM(balance), 0) AS total
            FROM wallets
            {channel_where}
            """,
            params,
        ).fetchone()["total"]

        donations = connection.execute(
            f"""
            SELECT COALESCE(SUM(donation_total), 0) AS total
            FROM wallets
            {channel_where}
            """,
            params,
        ).fetchone()["total"]

        tasks = connection.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM tasks
            WHERE is_active = 1
            {"AND channel_id = ?" if channel_id is not None else ""}
            """,
            params,
        ).fetchone()["total"]

        spins = connection.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM wheel_spins
            {channel_where}
            """,
            params,
        ).fetchone()["total"]

        return {
            "users": int(users),
            "points": int(points),
            "donations": int(donations),
            "tasks": int(tasks),
            "spins": int(spins),
        }


def audit_log(
    admin_id: int,
    action: str,
    details: str = "",
) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO audit_log (
                admin_id,
                action,
                details,
                created_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                admin_id,
                action,
                details,
                now_iso(),
            ),
        )

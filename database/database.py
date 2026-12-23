import os
import asyncpg
from dotenv import load_dotenv
from core.dependency import get_current_user
from fastapi import Depends
import socket

load_dotenv()

ADMIN_URL = os.getenv("ADMIN_URL")
DATABASE_URL = os.getenv("DATABASE_URL")

pool: asyncpg.Pool = None
admin_pool: asyncpg.Pool = None

async def init_pools():
    global pool, admin_pool
    
    # app pool — used for every request
    pool = await asyncpg.create_pool(
        dsn=DATABASE_URL,
        min_size=2,
        max_size=10,
    )
    
    # admin pool — used only for init_db
    admin_pool = await asyncpg.create_pool(
        dsn=ADMIN_URL,
        min_size=1,
        max_size=2,
    )

# fastapi dependency — every route that needs db gets a connection from here
async def get_db():
    async with pool.acquire() as conn:
        yield conn

# for protected routes — token required, RLS applied
async def get_authenticated_db(
    user_id: int = Depends(get_current_user),
):
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "SELECT set_config('app.current_user_id', $1, true)",
                str(user_id),
            )
            yield conn

async def init_db():
    async with admin_pool.acquire() as conn:
        # create users table
        #`await conn.execute("""DROP TABLE IF EXISTS users, messages, conversations, sessions CASCADE;""")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id              SERIAL PRIMARY KEY,
                email           VARCHAR(255) UNIQUE NOT NULL,
                password_hash   VARCHAR(255) NOT NULL,
                google_id       VARCHAR(255) UNIQUE,
                
                is_active       BOOLEAN NOT NULL DEFAULT TRUE,
                is_verified     BOOLEAN NOT NULL DEFAULT FALSE,
                created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                last_login      TIMESTAMPTZ,
                failed_login_attempts INT DEFAULT 0 NOT NULL,
                locked_until TIMESTAMPTZ DEFAULT NULL
            )
        """)
        await conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);""")
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id              SERIAL PRIMARY KEY,
                user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                refresh_token   VARCHAR(512) UNIQUE NOT NULL,
                is_revoked      BOOLEAN NOT NULL DEFAULT FALSE,
                created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                expires_at      TIMESTAMPTZ NOT NULL DEFAULT NOW() + INTERVAL '7 days'
            )
            
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id              SERIAL PRIMARY KEY,
                user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title           TEXT,
                created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS weak_areas (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                unit_code TEXT NOT NULL,
                code TEXT NOT NULL,
                title TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await conn.execute("""
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_schema = current_schema()
                      AND table_name = 'weak_areas'
                      AND column_name = 'student_id'
                ) AND NOT EXISTS (
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_schema = current_schema()
                      AND table_name = 'weak_areas'
                      AND column_name = 'user_id'
                ) THEN
                    ALTER TABLE weak_areas
                        ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE;
                    ALTER TABLE weak_areas ALTER COLUMN student_id DROP NOT NULL;
                    ALTER TABLE weak_areas DROP CONSTRAINT IF EXISTS uq_student_code;
                END IF;
            END
            $$;
        """)
        await conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS uq_weak_areas_user_code
                ON weak_areas (user_id, code)
        """)

        # await conn.execute("""
        #     CREATE TABLE IF NOT EXISTS messages (
        #         id                  SERIAL PRIMARY KEY,
        #         conversation_id     INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        #         role                TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
        #         content             TEXT NOT NULL,
        #         created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
        #     )
        # """)

        # await conn.execute("""
        #     CREATE OR REPLACE FUNCTION register_user(p_email VARCHAR, p_password_hash VARCHAR)
        #     RETURNS INTEGER
        #     LANGUAGE SQL
        #     AS $function$
        #         INSERT INTO users (email, password_hash)
        #         VALUES (p_email, p_password_hash)
        #         RETURNING id
        #     $function$;
        # """)

        # await conn.execute("""
        #     CREATE OR REPLACE FUNCTION create_session(p_user_id INTEGER, p_refresh_token VARCHAR)
        #     RETURNS VOID
        #     LANGUAGE SQL
        #     AS $function$
        #         INSERT INTO sessions (user_id, refresh_token)
        #         VALUES (p_user_id, p_refresh_token)
        #     $function$;
        # """)

        # await conn.execute("""
        #     CREATE OR REPLACE FUNCTION get_user_for_login(p_email VARCHAR)
        #     RETURNS TABLE (
        #         id INTEGER,
        #         email VARCHAR,
        #         password_hash VARCHAR,
        #         google_id VARCHAR,
        #         is_active BOOLEAN,
        #         is_verified BOOLEAN,
        #         created_at TIMESTAMPTZ,
        #         updated_at TIMESTAMPTZ,
        #         last_login TIMESTAMPTZ,
        #         failed_login_attempts INTEGER,
        #         locked_until TIMESTAMPTZ
        #     )
        #     LANGUAGE SQL
        #     AS $function$
        #         SELECT
        #             u.id, u.email, u.password_hash, u.google_id,
        #             u.is_active, u.is_verified, u.created_at, u.updated_at,
        #             u.last_login, u.failed_login_attempts, u.locked_until
        #         FROM users u
        #         WHERE u.email = p_email
        #     $function$;
        # """)

        # await conn.execute("""
        #     CREATE OR REPLACE FUNCTION lock_user_account(
        #         p_user_id INTEGER,
        #         p_failed_attempts INTEGER,
        #         p_locked_until TIMESTAMPTZ
        #     )
        #     RETURNS VOID
        #     LANGUAGE SQL
        #     AS $function$
        #         UPDATE users
        #         SET failed_login_attempts = p_failed_attempts,
        #             locked_until = p_locked_until
        #         WHERE id = p_user_id
        #     $function$;
        # """)

        # await conn.execute("""
        #     CREATE OR REPLACE FUNCTION increment_failed_login(
        #         p_user_id INTEGER,
        #         p_failed_attempts INTEGER
        #     )
        #     RETURNS VOID
        #     LANGUAGE SQL
        #     AS $function$
        #         UPDATE users
        #         SET failed_login_attempts = p_failed_attempts
        #         WHERE id = p_user_id
        #     $function$;
        # """)

        # await conn.execute("""
        #     CREATE OR REPLACE FUNCTION reset_login_attempts(
        #         p_user_id INTEGER,
        #         p_last_login TIMESTAMPTZ
        #     )
        #     RETURNS VOID
        #     LANGUAGE SQL
        #     AS $function$
        #         UPDATE users
        #         SET failed_login_attempts = 0,
        #             locked_until = NULL,
        #             last_login = p_last_login
        #         WHERE id = p_user_id
        #     $function$;
        # """)

        # await conn.execute("""
        #     CREATE OR REPLACE FUNCTION get_valid_session(p_refresh_token VARCHAR)
        #     RETURNS TABLE (
        #         id INTEGER,
        #         user_id INTEGER,
        #         refresh_token VARCHAR,
        #         is_revoked BOOLEAN,
        #         created_at TIMESTAMPTZ,
        #         expires_at TIMESTAMPTZ
        #     )
        #     LANGUAGE SQL
        #     AS $function$
        #         SELECT
        #             s.id, s.user_id, s.refresh_token, s.is_revoked,
        #             s.created_at, s.expires_at
        #         FROM sessions s
        #         WHERE s.refresh_token = p_refresh_token
        #           AND s.is_revoked = FALSE
        #           AND s.expires_at > NOW()
        #     $function$;
        # """)

        # await conn.execute("""
        #     CREATE OR REPLACE FUNCTION revoke_session(p_refresh_token VARCHAR)
        #     RETURNS VOID
        #     LANGUAGE SQL
        #     AS $function$
        #         UPDATE sessions
        #         SET is_revoked = TRUE
        #         WHERE refresh_token = p_refresh_token
        #     $function$;
        # """)
        
async def close_pools():
    await pool.close()
    await admin_pool.close()
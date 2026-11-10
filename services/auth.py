from datetime import datetime, timezone, timedelta
from fastapi import status, HTTPException
import asyncpg
from schemas.user import UserRegisterSchema, UserLoginSchema
from schemas.token import TokenSchema
from core.security import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_token_type,
)
from core.exceptions import (
    InvalidCredentialsException,
    EmailAlreadyExistsException,
    InvalidTokenException,
    TokenTypeMismatchException,
    # TooManyRequestException
)


async def register_user(
    data: UserRegisterSchema,
    db: asyncpg.Connection,
) -> TokenSchema:

    # check if email already exists
    # existing_user = await db.fetchrow(
    #     "SELECT id FROM users WHERE email = $1", data.email
    # )

    # if existing_user:
    #     raise EmailAlreadyExistsException
    password_hash = hash_password(data.password)
    try:
        await db.execute(
    """
    INSERT INTO users (email, password_hash)
    VALUES ($1, $2)
    """,
    data.email,
    password_hash,
)
    except asyncpg.UniqueViolationError:
        raise EmailAlreadyExistsException
    new_user_id = await db.fetchval("SELECT lastval()")
    print(f"PASSWORD-{password_hash}")
    # insert user and get the new id back
    # new_user = await db.fetchrow(
    #     """
    #     INSERT INTO users (email, password_hash)
    #     VALUES ($1, $2)
    #     RETURNING id
    #     """,
    #     data.email,
    #     password_hash,
    # )

    token_data = {"sub": str(new_user_id)}

    access_token  = create_access_token(token_data)
    refresh_token = create_refresh_token(token_data)

    # insert session
    await db.execute(
        """
        INSERT INTO sessions (user_id, refresh_token)
        VALUES ($1, $2)
        """,
        new_user_id,
        refresh_token,
    )

    return {
    "access_token": access_token,
    "refresh_token": refresh_token,
}


async def login_user(
    data: UserLoginSchema,
    db: asyncpg.Connection,
) -> TokenSchema:

    user = await db.fetchrow(
        "SELECT * FROM get_user_for_login($1)", data.email
        #"SELECT * FROM users WHERE email = $1", data.email
    )

    if not user:
        raise InvalidCredentialsException
    if not user["is_active"]:
        raise InvalidCredentialsException
    now = datetime.now(timezone.utc)
    if user.get("locked_until") and user["locked_until"] > now:
       remaining_seconds = int((user["locked_until"] - now).total_seconds())
       remaining_minutes = max(1, remaining_seconds // 60)
       raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"Account temporarily locked due to multiple failed attempts. Try again in {remaining_minutes} minute(s)."
    )
    if not verify_password(data.password, user["password_hash"]):
        new_failed_attempts = user.get("failed_login_attempts", 0) + 1
        #print(f"****************{new_failed_attempts}")
        if new_failed_attempts >= 5:
            lock_duration = now + timedelta(minutes=15)
            await db.execute(
            "SELECT lock_user_account($1, $2, $3)",
            user["id"], new_failed_attempts, lock_duration
        )
            # await db.execute(
            # "UPDATE users SET failed_login_attempts = $1, locked_until = $2 WHERE id = $3",
            # new_failed_attempts, lock_duration, user["id"]
        #)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Account temporarily locked due to multiple failed attempts. Try again in 15 minute(s)."
            )
        else:
            await db.execute(
            "SELECT increment_failed_login($1, $2)",
            user["id"], new_failed_attempts
        )
        #  await db.execute(
        #     "UPDATE users SET failed_login_attempts = $1 WHERE id = $2",
        #     new_failed_attempts, user["id"]
        # )       
            raise InvalidCredentialsException

    

    # update last login
    # await db.execute(
    #     "UPDATE users SET last_login = $1 WHERE id = $2",
    #     datetime.now(timezone.utc),
    #     user["id"],
    # )
    #print("ARE YOU PRINTING?")
    await db.execute(
    "SELECT reset_login_attempts($1, $2)",
    user["id"], now
)
#     await db.execute(
#     """
#     UPDATE users 
#     SET failed_login_attempts = 0, locked_until = NULL, last_login = $1 
#     WHERE id = $2
#     """,
#     now,
#     user["id"],
# )
    token_data = {"sub": str(user["id"])}

    access_token  = create_access_token(token_data)
    refresh_token = create_refresh_token(token_data)

    await db.execute(
        """
        INSERT INTO sessions (user_id, refresh_token)
        VALUES ($1, $2)
        """,
        user["id"],
        refresh_token,
    )

    return {
    "access_token": access_token,
    "refresh_token": refresh_token,
}

#the front-end automatically calls this when the acces token is expired

async def refresh_access_token(
    refresh_token: str,
    db: asyncpg.Connection,
) -> TokenSchema:

    payload = decode_token(refresh_token)

    if payload is None:
        raise InvalidTokenException

    if not verify_token_type(payload, "refresh"):
        raise TokenTypeMismatchException

    session = await db.fetchrow("SELECT * FROM get_valid_session($1)", refresh_token)

    if not session:
        raise InvalidTokenException

    token_data = {"sub": payload["sub"]}
    access_token=create_access_token(token_data)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
    }

async def logout_user(
    refresh_token: str,
    db: asyncpg.Connection,
) -> None:

    await db.execute("SELECT revoke_session($1)", refresh_token)
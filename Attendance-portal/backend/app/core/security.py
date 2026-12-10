# ==============================================================================
# Password hashing/verification (bcrypt) and JWT access token utilities.
# Connected modules: passlib, python-jose, fastapi, app.core.config.
# ==============================================================================

# Date/time, JWT, password hashing, OAuth2, and security config imports
from datetime import datetime, timedelta
from jose import jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from app.core.config import SECRET_KEY, ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES

# Configure bcrypt password hashing and bearer token extraction from the login endpoint
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")


# Purpose: Hash a plain-text password with bcrypt for secure storage.
# Inputs: password (plain-text string).
# Outputs: Bcrypt password hash string.
def hash_password(password: str):
    return pwd_context.hash(password)

# Purpose: Verify a plain-text password against a stored bcrypt hash.
# Inputs: plain_password (raw string), hashed_password (stored bcrypt hash).
# Outputs: True if the password matches the hash, False otherwise.
def verify_password(plain_password: str, hashed_password: str):
    return pwd_context.verify(plain_password, hashed_password)


# JWT creation and decoding helpers


# Purpose: Create a signed JWT access token with an expiration timestamp.
# Inputs: data (dict of payload claims such as sub, role, emp_code).
# Outputs: Encoded JWT string.
def create_access_token(data: dict):
    # Copy claims so the caller's dict is not mutated
    to_encode = data.copy()

    # Attach UTC expiration timestamp based on configured lifetime
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})

    # Sign and encode the JWT payload
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

# Purpose: FastAPI dependency that validates and decodes a bearer JWT token.
# Inputs: token (bearer token string extracted by oauth2_scheme).
# Outputs: Decoded JWT payload dict; raises HTTP 401 if invalid or expired.
def decode_access_token(token: str = Depends(oauth2_scheme)):
    # Decode the token and reject any signature or expiration errors with 401
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except JWTError:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )

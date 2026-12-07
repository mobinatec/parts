from datetime import datetime, timedelta, timezone
import jwt
from pwdlib import PasswordHash
from ..config import settings
pwd=PasswordHash.recommended()

def hash_password(value:str)->str: return pwd.hash(value)
def verify_password(value:str, hashed:str)->bool: return pwd.verify(value, hashed)
def make_access(sub:str, role:str):
    return jwt.encode({'sub':sub,'role':role,'type':'access','exp':datetime.now(timezone.utc)+timedelta(minutes=settings.access_minutes)}, settings.jwt_secret, algorithm='HS256')
def make_refresh(sub:str):
    return jwt.encode({'sub':sub,'type':'refresh','exp':datetime.now(timezone.utc)+timedelta(days=settings.refresh_days)}, settings.jwt_refresh_secret, algorithm='HS256')
def decode_access(token:str): return jwt.decode(token, settings.jwt_secret, algorithms=['HS256'])
def decode_refresh(token:str): return jwt.decode(token, settings.jwt_refresh_secret, algorithms=['HS256'])

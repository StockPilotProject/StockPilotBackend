import os
from functools import lru_cache
from supabase import create_client, Client


@lru_cache
def service_client() -> Client:
    """
    Supabase client using the service_role key.
    Bypasses Row Level Security — callers MUST scope writes to a verified user_id.
    Server-side only; the service_role key never reaches the browser.
    """
    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    return create_client(url, key)

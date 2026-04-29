import os
import django
from django.core.management import call_command

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

try:
    print("Running makemigrations...")
    call_command('makemigrations', 'frontend')
    print("Running migrate...")
    call_command('migrate')
    print("Migration successful!")
except Exception as e:
    print(f"Error: {e}")

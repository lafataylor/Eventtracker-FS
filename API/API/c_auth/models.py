from django.db import models
from django.contrib.auth.models import AbstractUser

# Custom user models here.
class User(AbstractUser):
    email = models.CharField(max_length=255, unique=True)
    password = models.CharField(max_length=255)
    # Login stays on email. username is an optional public handle the
    # signed-in person can edit on Account and Settings (2026-12-11).
    # Existing accounts stay empty until that person types one.
    username = models.CharField(max_length=80, null=True, blank=True)
    usertype = models.CharField(max_length=50, default='admin')
    firstName = models.CharField(max_length=255, null=True, blank=True)
    lastName = models.CharField(max_length=255, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    linkedAccounts = models.CharField(max_length=255, null=True, blank=True)
    # Per-user landing city after login (LAF-232, 2026-12-11). Stored as the
    # dashless slug the site already uses in URLs ("losangeles"). Null means
    # never chosen, so login still opens Mexico City.
    defaultCity = models.CharField(max_length=80, null=True, blank=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []
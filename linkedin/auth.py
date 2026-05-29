"""Custom JWT authentication helpers.

Extends simplejwt's TokenObtainPairSerializer so users can log in with either
their username OR their email address — whichever they remember.
"""
from __future__ import annotations

from django.contrib.auth.models import User
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView


class EmailOrUsernameTokenSerializer(TokenObtainPairSerializer):
    """Accept `username` field as either a username or an email address."""

    def validate(self, attrs):
        login = attrs.get(self.username_field, "").strip()
        # If it looks like an email and no user has that username, try email lookup.
        if "@" in login and not User.objects.filter(username=login).exists():
            user = User.objects.filter(email__iexact=login).first()
            if user:
                attrs[self.username_field] = user.username
        return super().validate(attrs)


class EmailOrUsernameTokenView(TokenObtainPairView):
    serializer_class = EmailOrUsernameTokenSerializer

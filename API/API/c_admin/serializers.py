from rest_framework import serializers
from rest_framework.serializers import ModelSerializer
from .models import Account, Logs, Keywords, UserFeedback, GeocodingCache, AccountDetail


class AccountSerializer(ModelSerializer):
    # LastRun is keyed by username string (not Account.id). Manage Accounts
    # shows "Last run: 2h ago"; the view passes a prefetched map via context
    # so listing hundreds of accounts does not N+1. 2026-11-29 (LAF-104).
    last_run = serializers.SerializerMethodField()

    class Meta:
        model = Account
        fields = [
            "id",
            "is_personal",
            "created_at",
            "user",
            "forLocation",
            "status",
            "track_feed",
            "track_stories",
            "last_run",
        ]

    def get_last_run(self, obj):
        last_runs = self.context.get('last_runs')
        if last_runs is None:
            return None
        return last_runs.get(obj.user)

    def validate_user(self, value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return value
        from .instagram_handle import is_instagram_handle
        if not is_instagram_handle(value):
            raise serializers.ValidationError(
                'Enter an Instagram handle, not a pasted account record.'
            )
        return value.strip()

class LogsSerializer(ModelSerializer):
    class Meta:
        model = Logs
        fields = '__all__'
        
class KeywordsSerializer(ModelSerializer):
    class Meta:
        model = Keywords
        fields = '__all__'

class UserFeedbackSerializer(ModelSerializer):
    class Meta:
        model = UserFeedback
        fields = '__all__'

class GeocodingCacheSerializer(ModelSerializer):
    class Meta:
        model = GeocodingCache
        fields = '__all__'

class AccountDetailSerializer(ModelSerializer):
    account_username = serializers.SerializerMethodField()

    class Meta:
        model = AccountDetail
        fields = ['id', 'account', 'account_username', 'field_name', 'value', 'mode', 'created_at', 'updated_at']

    def get_account_username(self, obj):
        return obj.account.user if obj.account else None


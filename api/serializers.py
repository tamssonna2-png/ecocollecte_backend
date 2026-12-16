from rest_framework import serializers
from .models import (
    User, Zone, Plan, CollectionSlot, Subscription,
    OnDemandRequest, Collection, Payment, FaqEntry
)


class ZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = Zone
        fields = '__all__'


class UserSerializer(serializers.ModelSerializer):
    zone_nom = serializers.CharField(source='zone.nom', read_only=True)

    class Meta:
        model = User
        fields = [
            'id', 'email', 'username', 'first_name', 'last_name',
            'telephone', 'adresse', 'quartier', 'zone', 'zone_nom', 'role'
        ]
        read_only_fields = ['id', 'email', 'role']


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    password_confirm = serializers.CharField(write_only=True, min_length=8)
    zone_nom = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = User
        fields = [
            'email', 'password', 'password_confirm', 'first_name', 'last_name',
            'telephone', 'adresse', 'quartier', 'zone', 'zone_nom'
        ]

    def validate(self, attrs):
        if attrs.get('password') != attrs.get('password_confirm'):
            raise serializers.ValidationError({'password_confirm': 'Les mots de passe ne correspondent pas.'})
        return attrs

    def create(self, validated_data):
        validated_data.pop('password_confirm', None)
        zone_nom = (validated_data.pop('zone_nom', '') or '').strip()
        zone = validated_data.get('zone')
        if not zone and zone_nom:
            zone, _ = Zone.objects.get_or_create(nom=zone_nom, defaults={'ville': 'Yaoundé'})
        email = validated_data['email']
        return User.objects.create_user(
            username=email,
            email=email,
            password=validated_data['password'],
            first_name=validated_data.get('first_name', ''),
            last_name=validated_data.get('last_name', ''),
            telephone=validated_data.get('telephone', ''),
            adresse=validated_data.get('adresse', ''),
            quartier=validated_data.get('quartier', zone_nom),
            zone=zone,
            role='CLIENT',
        )


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = '__all__'


class CollectionSlotSerializer(serializers.ModelSerializer):
    zone_nom = serializers.CharField(source='zone.nom', read_only=True)

    class Meta:
        model = CollectionSlot
        fields = ['id', 'zone', 'zone_nom', 'jour_semaine', 'heure_debut', 'heure_fin', 'capacite']


class SubscriptionSerializer(serializers.ModelSerializer):
    plan_detail = PlanSerializer(source='plan', read_only=True)
    slots_detail = CollectionSlotSerializer(source='slots', many=True, read_only=True)

    class Meta:
        model = Subscription
        fields = ['id', 'plan', 'plan_detail', 'statut', 'slots', 'slots_detail', 'date_debut', 'date_fin']
        read_only_fields = ['id', 'statut', 'date_debut']


class OnDemandRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = OnDemandRequest
        fields = '__all__'
        read_only_fields = ['id', 'client', 'statut', 'frais', 'agent', 'created_at']


class CollectionSerializer(serializers.ModelSerializer):
    client_nom = serializers.CharField(source='client.first_name', read_only=True)
    client_adresse = serializers.CharField(source='client.adresse', read_only=True)

    class Meta:
        model = Collection
        fields = [
            'id', 'client', 'client_nom', 'client_adresse',
            'agent', 'date_prevue', 'type', 'statut', 'poids_kg', 'frais_supp'
        ]


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = '__all__'
        read_only_fields = ['id', 'client', 'statut', 'reference', 'date']
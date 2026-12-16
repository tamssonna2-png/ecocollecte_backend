from django.db import models
from django.contrib.auth.models import AbstractUser


class Zone(models.Model):
    nom = models.CharField(max_length=100)
    ville = models.CharField(max_length=100, default='Yaoundé')

    def __str__(self):
        return f"{self.nom} ({self.ville})"


class User(AbstractUser):
    ROLE_CHOICES = [
        ('CLIENT', 'Client'),
        ('AGENT', 'Agent de collecte'),
        ('ADMIN', 'Administrateur'),
    ]
    email = models.EmailField(unique=True)
    telephone = models.CharField(max_length=20, blank=True)
    adresse = models.CharField(max_length=255, blank=True)
    quartier = models.CharField(max_length=100, blank=True)
    zone = models.ForeignKey(Zone, null=True, blank=True, on_delete=models.SET_NULL)
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='CLIENT')
    is_email_verified = models.BooleanField(default=False)
    otp_code = models.CharField(max_length=6, blank=True)
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username']

    def __str__(self):
        return f"{self.email} ({self.role})"


class Plan(models.Model):
    CODE_CHOICES = [('STANDARD', 'Standard'), ('VIP', 'VIP')]
    code = models.CharField(max_length=20, choices=CODE_CHOICES, unique=True)
    nom = models.CharField(max_length=100)
    tarif_mensuel = models.IntegerField()
    quota_hebdo_kg = models.FloatField(default=20.0)
    tarif_kg_supp = models.IntegerField(default=150)
    jours_max = models.IntegerField(default=2)
    illimite = models.BooleanField(default=False)
    prioritaire = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.nom} ({self.tarif_mensuel} FCFA)"


class CollectionSlot(models.Model):
    zone = models.ForeignKey(Zone, on_delete=models.CASCADE, related_name='slots')
    jour_semaine = models.CharField(max_length=20)
    heure_debut = models.TimeField()
    heure_fin = models.TimeField()
    capacite = models.IntegerField(default=20)

    def __str__(self):
        return f"{self.zone.nom} - {self.jour_semaine} ({self.heure_debut}-{self.heure_fin})"


class Subscription(models.Model):
    STATUT_CHOICES = [
        ('EN_ATTENTE', 'En attente de paiement'),
        ('ACTIF', 'Actif'),
        ('SUSPENDU', 'Suspendu'),
        ('RESILIE', 'Résilié'),
    ]
    client = models.ForeignKey(User, on_delete=models.CASCADE, related_name='subscriptions')
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT)
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default='EN_ATTENTE')
    slots = models.ManyToManyField(CollectionSlot, blank=True)
    date_debut = models.DateField(auto_now_add=True)
    date_fin = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"{self.client.email} - {self.plan.code} ({self.statut})"


class OnDemandRequest(models.Model):
    STATUT_CHOICES = [
        ('EN_ATTENTE', 'En attente'),
        ('ACCEPTEE', 'Acceptée'),
        ('REFUSEE', 'Refusée'),
    ]
    client = models.ForeignKey(User, on_delete=models.CASCADE, related_name='ondemand_requests')
    poids_estime_kg = models.FloatField()
    date_souhaitee = models.DateTimeField()
    adresse = models.CharField(max_length=255)
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default='EN_ATTENTE')
    frais = models.IntegerField(default=0)
    agent = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='assigned_ondemands'
    )
    created_at = models.DateTimeField(auto_now_add=True)


class Collection(models.Model):
    TYPE_CHOICES = [('PLANIFIEE', 'Planifiée'), ('A_LA_DEMANDE', 'À la demande')]
    STATUT_CHOICES = [
        ('PLANIFIEE', 'Planifiée'),
        ('EN_COURS', 'En cours'),
        ('FAITE', 'Faite'),
        ('ANNULEE', 'Annulée'),
    ]
    client = models.ForeignKey(User, on_delete=models.CASCADE, related_name='collections')
    agent = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='agent_collections'
    )
    date_prevue = models.DateField()
    type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='PLANIFIEE')
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default='PLANIFIEE')
    poids_kg = models.FloatField(default=0.0)
    frais_supp = models.IntegerField(default=0)


class Payment(models.Model):
    TYPE_CHOICES = [
        ('ABONNEMENT', 'Abonnement'),
        ('EXCES', 'Excès de quota'),
        ('A_LA_DEMANDE', 'Collecte à la demande'),
    ]
    METHODE_CHOICES = [('MOBILE_MONEY', 'Mobile Money'), ('CARTE', 'Carte bancaire')]
    STATUT_CHOICES = [
        ('EN_ATTENTE', 'En attente'),
        ('REUSSI', 'Réussi'),
        ('ECHEC', 'Échec'),
    ]
    client = models.ForeignKey(User, on_delete=models.CASCADE, related_name='payments')
    type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    montant = models.IntegerField()
    methode = models.CharField(max_length=20, choices=METHODE_CHOICES, default='MOBILE_MONEY')
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default='EN_ATTENTE')
    reference = models.CharField(max_length=100, unique=True)
    subscription = models.ForeignKey(Subscription, null=True, blank=True, on_delete=models.SET_NULL)
    ondemand = models.ForeignKey(OnDemandRequest, null=True, blank=True, on_delete=models.SET_NULL)
    date = models.DateTimeField(auto_now_add=True)


class FaqEntry(models.Model):
    question = models.CharField(max_length=255)
    reponse = models.TextField()
    categorie = models.CharField(max_length=100, default='Général')

    def __str__(self):
        return self.question
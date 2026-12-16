import os
import django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from datetime import time
from api.models import Zone, Plan, CollectionSlot, FaqEntry, User

z1, _ = Zone.objects.get_or_create(nom='Bastos', ville='Yaoundé')
z2, _ = Zone.objects.get_or_create(nom='Mvan', ville='Yaoundé')
z3, _ = Zone.objects.get_or_create(nom='Biyem-Assi', ville='Yaoundé')

Plan.objects.get_or_create(
    code='STANDARD',
    defaults={
        'nom': 'Standard', 'tarif_mensuel': 5000,
        'quota_hebdo_kg': 20.0, 'tarif_kg_supp': 150,
        'jours_max': 2, 'illimite': False, 'prioritaire': False,
    },
)
Plan.objects.get_or_create(
    code='VIP',
    defaults={
        'nom': 'VIP', 'tarif_mensuel': 15000,
        'quota_hebdo_kg': 999.0, 'tarif_kg_supp': 0,
        'jours_max': 3, 'illimite': True, 'prioritaire': True,
    },
)

for z in [z1, z2, z3]:
    CollectionSlot.objects.get_or_create(zone=z, jour_semaine='Lundi', heure_debut=time(8, 0), heure_fin=time(11, 0))
    CollectionSlot.objects.get_or_create(zone=z, jour_semaine='Mercredi', heure_debut=time(8, 0), heure_fin=time(11, 0))
    CollectionSlot.objects.get_or_create(zone=z, jour_semaine='Vendredi', heure_debut=time(14, 0), heure_fin=time(17, 0))

faqs = [
    ("Quel est le tarif de l'abonnement Standard ?", "L'abonnement Standard coûte 5 000 FCFA/mois pour un quota de 20 kg/semaine (jusqu'à 2 jours/semaine).", "Tarifs"),
    ("Quel est le tarif de l'abonnement VIP ?", "L'abonnement VIP coûte 15 000 FCFA/mois avec collecte illimitée, prioritaire et jusqu'à 3 jours/semaine + collectes à la demande incluses.", "Tarifs"),
    ("Que se passe-t-il si je dépasse mon quota de 20 kg ?", "Pour les clients Standard, chaque kilogramme supplémentaire coûte 150 FCFA/kg.", "Quota"),
    ("Comment payer mon abonnement ?", "Vous pouvez payer directement dans l'application via Mobile Money ou Carte bancaire.", "Paiement"),
    ("Comment demander une collecte à la demande ?", "Allez dans l'onglet À la demande. C'est gratuit pour les VIP, et facturé 1 000 FCFA + 150 FCFA/kg pour les Standard.", "Collecte"),
]
for q, r, c in faqs:
    FaqEntry.objects.get_or_create(question=q, defaults={'reponse': r, 'categorie': c})

for email, role, nom in [
    ('client@ecocollecte.cm', 'CLIENT', 'Jean Client'),
    ('agent@ecocollecte.cm', 'AGENT', 'Paul Agent'),
    ('admin@ecocollecte.cm', 'ADMIN', 'Admin Eco'),
]:
    if not User.objects.filter(email=email).exists():
        u = User.objects.create_user(username=email, email=email, password='password123', first_name=nom, role=role, zone=z1)
        if role == 'ADMIN':
            u.is_staff = True
            u.is_superuser = True
            u.save()

print("Données de test créées avec succès !")
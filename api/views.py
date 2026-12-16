import json
import os
import re
import urllib.request
import uuid
from datetime import date, timedelta
from difflib import SequenceMatcher
from datetime import date, time, timedelta
from django.db.models import Sum
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
import random
from django.conf import settings
from django.core.mail import send_mail
from .models import (
    User, Zone, Plan, CollectionSlot, Subscription,
    OnDemandRequest, Collection, Payment, FaqEntry
)
from .serializers import (
    ZoneSerializer, UserSerializer, RegisterSerializer, PlanSerializer,
    CollectionSlotSerializer, SubscriptionSerializer,
    OnDemandRequestSerializer, CollectionSerializer, PaymentSerializer
)


# ==========================================
# PERMISSIONS PAR RÔLE (Sécurité § 9.1)
# ==========================================
class IsAgentOrAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role in ('AGENT', 'ADMIN')


class IsAdminRole(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == 'ADMIN'


# ==========================================
# LOGIQUE MÉTIER : QUOTA & CHATBOT
# ==========================================
def calculer_quota_semaine(client):
    today = date.today()
    lundi = today - timedelta(days=today.weekday())
    dimanche = lundi + timedelta(days=6)

    total_kg = (
        Collection.objects.filter(
            client=client, statut='FAITE', date_prevue__range=[lundi, dimanche]
        ).aggregate(total=Sum('poids_kg'))['total']
        or 0.0
    )

    sub = Subscription.objects.filter(client=client, statut='ACTIF').select_related('plan').last()
    if not sub:
        return {
            'plan': None,
            'quota_kg': 0,
            'total_semaine_kg': total_kg,
            'excedent_kg': 0,
            'frais_supp': 0,
            'illimite': False,
        }

    plan = sub.plan
    if plan.illimite:
        excedent = 0.0
        frais = 0
    else:
        excedent = max(0.0, total_kg - plan.quota_hebdo_kg)
        frais = int(round(excedent * plan.tarif_kg_supp))

    return {
        'plan': plan.nom,
        'code_plan': plan.code,
        'quota_kg': plan.quota_hebdo_kg,
        'total_semaine_kg': round(total_kg, 2),
        'excedent_kg': round(excedent, 2),
        'frais_supp': frais,
        'illimite': plan.illimite,
    }


def envoyer_email_securise(destinataire, sujet, message, notifier_admin=False):
    if not settings.EMAIL_HOST_USER or not settings.EMAIL_HOST_PASSWORD:
        return
    try:
        if destinataire:
            send_mail(
                sujet,
                message,
                settings.DEFAULT_FROM_EMAIL,
                [destinataire],
                fail_silently=True,
            )
        if notifier_admin and settings.ADMIN_NOTIFICATION_EMAIL:
            send_mail(
                f"[ADMIN EcoCollecte] {sujet}",
                f"Client : {destinataire}\n\n{message}",
                settings.DEFAULT_FROM_EMAIL,
                [settings.ADMIN_NOTIFICATION_EMAIL],
                fail_silently=True,
            )
    except Exception:
        pass



STOP_WORDS = {
    'le', 'la', 'les', 'de', 'du', 'des', 'un', 'une', 'et', 'ou',
    'à', 'a', 'en', 'dans', 'sur', 'pour', 'par', 'est', 'sont',
    'quel', 'quelle', 'quels', 'quelles', 'que', 'qui', 'quoi',
    'comment', 'combien', 'mon', 'ma', 'mes', 'se', 'ce', 'il', 'je'
}


def _normaliser_texte(texte):
    mots = re.findall(r'\w+', (texte or '').lower())
    return [m for m in mots if m not in STOP_WORDS and len(m) > 1]


GEMINI_MODELS = [
    'gemini-3.5-flash-lite',
    'gemini-3.5-flash',
    'gemini-flash-lite-latest',
    'gemini-flash-latest',
    'gemini-3.1-flash-lite',
]

def repondre_chatbot(question, use_llm=True):
    question_clean = (question or '').strip()
    if not question_clean:
        return {'reponse': 'Veuillez poser une question.', 'source': None, 'score': 0.0, 'moteur': 'aucun'}

    faqs = list(FaqEntry.objects.all())

    # 1. Mode LLM avec cascade de modèles (si GEMINI_API_KEY est définie dans .env)
    api_key = os.getenv('GEMINI_API_KEY', '').strip()
    if use_llm and api_key and faqs:
        contexte_faq = "\n".join([f"- Q: {f.question}\n  R: {f.reponse}" for f in faqs])
        prompt = (
            "Tu es l'assistant officiel d'EcoCollecte, une plateforme de collecte de déchets ménagers. "
            "Réponds toujours dans la langue de l'interlocuteur.\n\n"

            "Comportement :\n"
            "1. Si le client te salue ou demande qui tu es, présente-toi brièvement et indique que tu peux l'aider sur : "
            "les tarifs, les abonnements, les créneaux de collecte, les paiements et les collectes à la demande.\n"
            "2. Pour toute question liée au service EcoCollecte, réponds de manière concise en te basant "
            "UNIQUEMENT sur la FAQ ci-dessous. N'invente jamais de tarif, de délai ou de règle qui n'y figure pas.\n"
            "3. Si la question est hors-sujet (météo, sport, culture générale, etc.) et que tu connais la réponse, "
            "donne une réponse très brève, sans entrer dans les détails.\n"
            "4. Si la question concerne EcoCollecte mais que la réponse n'est pas dans la FAQ, "
            "réponds exactement : \"Je n'ai pas assez d'informations sur ce point, veuillez contacter le support EcoCollecte.\"\n\n"

            f"FAQ :\n{contexte_faq}\n\n"
            f"Question client : {question_clean}"
        )
        payload = json.dumps({'contents': [{'parts': [{'text': prompt}]}]}).encode('utf-8')
        for model in GEMINI_MODELS:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json'})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    texte_llm = data['candidates'][0]['content']['parts'][0]['text'].strip()
                    return {
                        'reponse': texte_llm,
                        'source': f'FAQ + {model}',
                        'score': 1.0,
                        'moteur': f'gemini ({model})',
                    }
            except Exception:
                continue

    # 2. Mode FAQ par similarité
    q_words = set(_normaliser_texte(question_clean))
    best_entry = None
    best_score = 0.0

    for entry in faqs:
        t_words = set(_normaliser_texte(entry.question))
        overlap = len(q_words & t_words) / max(1, len(q_words | t_words))
        seq_score = SequenceMatcher(None, " ".join(sorted(q_words)), " ".join(sorted(t_words))).ratio() if q_words and t_words else 0.0
        score = max(overlap, seq_score * 0.8 if overlap > 0 else 0.0)
        if score > best_score:
            best_score = score
            best_entry = entry

    if best_entry and best_score >= 0.25:
        return {
            'reponse': best_entry.reponse,
            'source': best_entry.question,
            'categorie': best_entry.categorie,
            'score': round(best_score, 2),
            'moteur': 'faq_similarite',
        }

    return {
        'reponse': "Je n'ai pas assez d'informations sur ce point, veuillez contacter le support EcoCollecte.",
        'source': None,
        'score': round(best_score, 2),
        'moteur': 'faq_similarite',
    }


# ==========================================
# ENDPOINTS AUTH & PROFIL (UC01 - UC03)
# ==========================================
class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        user.otp_code = str(random.randint(100000, 999999))
        user.save()

        envoyer_email_securise(
            user.email,
            "Code de vérification EcoCollecte (OTP)",
            f"Bonjour {user.first_name},\n\nVotre code de vérification OTP est : {user.otp_code}\n\nL'équipe EcoCollecte.",
            notifier_admin=True,
        )

        refresh = RefreshToken.for_user(user)
        return Response({
            'user': UserSerializer(user).data,
            'access': str(refresh.access_token),
            'refresh': str(refresh),
            'otp_sent': True,
        }, status=status.HTTP_201_CREATED)


class SendOtpView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = (request.data.get('email') or '').strip()
        user = User.objects.filter(email=email).first()
        if not user:
            return Response({'detail': 'Utilisateur introuvable.'}, status=status.HTTP_404_NOT_FOUND)
        user.otp_code = str(random.randint(100000, 999999))
        user.save()
        envoyer_email_securise(
            user.email,
            "Nouveau code OTP EcoCollecte",
            f"Votre code de vérification OTP est : {user.otp_code}",
        )
        return Response({'detail': 'Code OTP envoyé par e-mail.'})


class VerifyOtpView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = (request.data.get('email') or '').strip()
        code = (request.data.get('otp_code') or '').strip()
        user = User.objects.filter(email=email).first()
        if not user or not user.otp_code or user.otp_code != code:
            return Response({'detail': 'Code OTP invalide.'}, status=status.HTTP_400_BAD_REQUEST)
        user.is_email_verified = True
        user.otp_code = ''
        user.save()
        return Response({'detail': 'E-mail vérifié avec succès.', 'is_email_verified': True})


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class ZoneListView(generics.ListAPIView):
    permission_classes = [permissions.AllowAny]
    queryset = Zone.objects.all()
    serializer_class = ZoneSerializer


class PlanListView(generics.ListAPIView):
    permission_classes = [permissions.AllowAny]
    queryset = Plan.objects.all()
    serializer_class = PlanSerializer


# ==========================================
# CRÉNEAUX & ABONNEMENTS (UC04 - UC06)
# ==========================================
class SlotListView(generics.ListAPIView):
    serializer_class = CollectionSlotSerializer

    def get_queryset(self):
        qs = CollectionSlot.objects.all()
        zone_id = self.request.query_params.get('zone')
        if zone_id:
            qs = qs.filter(zone_id=zone_id)
        return qs


class SubscriptionListCreateView(APIView):
    def get(self, request):
        subs = Subscription.objects.filter(client=request.user).order_by('-id')
        return Response(SubscriptionSerializer(subs, many=True).data)

    def post(self, request):
        plan_id = request.data.get('plan')
        plan = Plan.objects.get(id=plan_id)
        sub = Subscription.objects.create(client=request.user, plan=plan, statut='EN_ATTENTE')
        payment = Payment.objects.create(
            client=request.user,
            type='ABONNEMENT',
            montant=plan.tarif_mensuel,
            methode=request.data.get('methode', 'MOBILE_MONEY'),
            statut='EN_ATTENTE',
            reference=f"ECO-{uuid.uuid4().hex[:8].upper()}",
            subscription=sub,
        )
        return Response({
            'subscription': SubscriptionSerializer(sub).data,
            'payment': PaymentSerializer(payment).data,
        }, status=status.HTTP_201_CREATED)


class SubscriptionSlotsView(APIView):
    def post(self, request, pk):
        sub = Subscription.objects.get(id=pk, client=request.user)
        slot_ids = request.data.get('slot_ids', [])
        custom_slots = request.data.get('custom_slots', [])

        if len(slot_ids) + len(custom_slots) > sub.plan.jours_max:
            return Response(
                {'detail': f"Maximum {sub.plan.jours_max} créneau(x) autorisé(s) pour le plan {sub.plan.nom}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        selected_slots = list(CollectionSlot.objects.filter(id__in=slot_ids))
        user_zone = request.user.zone or Zone.objects.first()

        for cs in custom_slots:
            jour = (cs.get('jour_semaine') or '').strip()
            h_deb_str = cs.get('heure_debut', '08:00')
            h_fin_str = cs.get('heure_fin', '11:00')
            if jour and user_zone:
                hd = time(*[int(x) for x in h_deb_str.split(':')[:2]])
                hf = time(*[int(x) for x in h_fin_str.split(':')[:2]])
                slot_obj, _ = CollectionSlot.objects.get_or_create(
                    zone=user_zone, jour_semaine=jour, heure_debut=hd, heure_fin=hf
                )
                selected_slots.append(slot_obj)

        sub.slots.set(selected_slots)
        for idx, _ in enumerate(selected_slots):
            Collection.objects.get_or_create(
                client=request.user,
                date_prevue=date.today() + timedelta(days=idx + 1),
                type='PLANIFIEE',
                defaults={'statut': 'PLANIFIEE'},
            )
        return Response(SubscriptionSerializer(sub).data)

# ==========================================
# QUOTA, À LA DEMANDE & COLLECTES (UC07, UC10, UC22-UC23)
# ==========================================
class QuotaCurrentView(APIView):
    def get(self, request):
        return Response(calculer_quota_semaine(request.user))


class OnDemandView(APIView):
    def get(self, request):
        if request.user.role == 'ADMIN':
            qs = OnDemandRequest.objects.all().order_by('-id')
        else:
            qs = OnDemandRequest.objects.filter(client=request.user).order_by('-id')
        return Response(OnDemandRequestSerializer(qs, many=True).data)

    def post(self, request):
        serializer = OnDemandRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sub = Subscription.objects.filter(client=request.user, statut='ACTIF').select_related('plan').last()
        poids = float(serializer.validated_data['poids_estime_kg'])
        if sub and sub.plan.illimite:
            frais = 0
            statut_demande = 'ACCEPTEE'
        else:
            frais = int(1000 + poids * 150)
            statut_demande = 'EN_ATTENTE'

        demande = serializer.save(client=request.user, frais=frais, statut=statut_demande)
        Collection.objects.create(
            client=request.user,
            date_prevue=demande.date_souhaitee.date(),
            type='A_LA_DEMANDE',
            statut='PLANIFIEE',
        )
        payment = None
        if frais > 0:
            payment = Payment.objects.create(
                client=request.user,
                type='A_LA_DEMANDE',
                montant=frais,
                methode='MOBILE_MONEY',
                statut='EN_ATTENTE',
                reference=f"ECO-{uuid.uuid4().hex[:8].upper()}",
                ondemand=demande,
            )

        envoyer_email_securise(
            request.user.email,
            "Demande de collecte à la demande enregistrée",
            f"Poids estimé : {demande.poids_estime_kg} kg | Frais : {demande.frais} FCFA | Statut : {demande.statut}",
            notifier_admin=True,
        )
        return Response({
            'ondemand': OnDemandRequestSerializer(demande).data,
            'payment': PaymentSerializer(payment).data if payment else None,
        }, status=status.HTTP_201_CREATED)


class OnDemandAdminUpdateView(APIView):
    permission_classes = [IsAdminRole]

    def patch(self, request, pk):
        demande = OnDemandRequest.objects.get(id=pk)
        if 'statut' in request.data:
            demande.statut = request.data['statut']
        if 'frais' in request.data:
            demande.frais = int(request.data['frais'])
        if 'agent' in request.data:
            demande.agent_id = request.data['agent']
        demande.save()
        return Response(OnDemandRequestSerializer(demande).data)


class CollectionMineView(APIView):
    def get(self, request):
        if request.user.role == 'AGENT':
            qs = Collection.objects.all().order_by('date_prevue')
        elif request.user.role == 'ADMIN':
            qs = Collection.objects.all().order_by('-date_prevue')
        else:
            qs = Collection.objects.filter(client=request.user).order_by('date_prevue')
        return Response(CollectionSerializer(qs, many=True).data)


class CollectionUpdateView(APIView):
    permission_classes = [IsAgentOrAdmin]

    def patch(self, request, pk):
        col = Collection.objects.get(id=pk)
        col.poids_kg = float(request.data.get('poids_kg', col.poids_kg))
        col.statut = request.data.get('statut', 'FAITE')
        if request.user.role == 'AGENT' and not col.agent:
            col.agent = request.user
        col.save()

        quota_info = calculer_quota_semaine(col.client)
        if col.statut == 'FAITE' and quota_info['frais_supp'] > 0:
            col.frais_supp = quota_info['frais_supp']
            col.save()
            Payment.objects.create(
                client=col.client,
                type='EXCES',
                montant=quota_info['frais_supp'],
                methode='MOBILE_MONEY',
                statut='EN_ATTENTE',
                reference=f"ECO-{uuid.uuid4().hex[:8].upper()}",
            )
        
        msg_col = f"Votre collecte du {col.date_prevue} est marquée {col.statut} (Poids : {col.poids_kg} kg)."
        if col.frais_supp > 0:
            msg_col += f"\nExcédent de quota détecté : {col.frais_supp} FCFA de frais supplémentaires à régler dans l'application."
            envoyer_email_securise(col.client.email, "Mise à jour de votre collecte", msg_col, notifier_admin=True)
        return Response({'collection': CollectionSerializer(col).data, 'quota': quota_info})


# ==========================================
# PAIEMENTS (UC08, UC09, UC11, UC12, UC20)
# ==========================================
class PaymentListCreateView(APIView):
    def get(self, request):
        if request.user.role == 'ADMIN':
            qs = Payment.objects.all().order_by('-date')
        else:
            qs = Payment.objects.filter(client=request.user).order_by('-date')
        return Response(PaymentSerializer(qs, many=True).data)

    def post(self, request):
        payment_id = request.data.get('payment_id')
        methode = request.data.get('methode', 'MOBILE_MONEY')
        if payment_id:
            payment = Payment.objects.get(id=payment_id, client=request.user)
            if payment.statut == 'REUSSI':
                return Response({'detail': 'Paiement déjà validé.', 'payment': PaymentSerializer(payment).data})
            payment.methode = methode
            payment.statut = 'REUSSI'
            payment.save()
        else:
            payment = Payment.objects.create(
                client=request.user,
                type=request.data.get('type', 'ABONNEMENT'),
                montant=int(request.data.get('montant', 5000)),
                methode=methode,
                statut='REUSSI',
                reference=f"ECO-{uuid.uuid4().hex[:8].upper()}",
            )

        if payment.subscription:
            payment.subscription.statut = 'ACTIF'
            payment.subscription.save()
        if payment.ondemand:
            payment.ondemand.statut = 'ACCEPTEE'
            payment.ondemand.save()

        envoyer_email_securise(
            request.user.email,
            f"Reçu de paiement {payment.reference}",
            f"Votre paiement de {payment.montant} FCFA ({payment.type}) via {payment.methode} a été confirmé.\nRéférence : {payment.reference}",
            notifier_admin=True,
        )
        return Response(PaymentSerializer(payment).data)


# ==========================================
# ADMIN : AGENTS & AFFECTATIONS (UC16, UC18)
# ==========================================
class CollectorListCreateView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        agents = User.objects.filter(role='AGENT')
        return Response(UserSerializer(agents, many=True).data)

    def post(self, request):
        email = request.data.get('email')
        password = request.data.get('password', 'agent1234')
        user = User.objects.create_user(
            username=email,
            email=email,
            password=password,
            first_name=request.data.get('first_name', ''),
            last_name=request.data.get('last_name', ''),
            telephone=request.data.get('telephone', ''),
            zone_id=request.data.get('zone'),
            role='AGENT',
        )
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class AssignmentView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        agent_id = request.data.get('agent_id')
        collection_id = request.data.get('collection_id')
        agent = User.objects.get(id=agent_id, role='AGENT')
        col = Collection.objects.get(id=collection_id)
        col.agent = agent
        col.save()
        return Response(CollectionSerializer(col).data)


# ==========================================
# DASHBOARD PAR RÔLE (UC14)
# ==========================================
class DashboardView(APIView):
    def get(self, request):
        user = request.user
        if user.role == 'CLIENT':
            sub = Subscription.objects.filter(client=user, statut='ACTIF').select_related('plan').last()
            return Response({
                'role': 'CLIENT',
                'abonnement': SubscriptionSerializer(sub).data if sub else None,
                'quota': calculer_quota_semaine(user),
                'prochaines_collectes': CollectionSerializer(
                    Collection.objects.filter(client=user, statut='PLANIFIEE').order_by('date_prevue')[:5],
                    many=True,
                ).data,
                'paiements_en_attente': PaymentSerializer(
                    Payment.objects.filter(client=user, statut='EN_ATTENTE'), many=True
                ).data,
            })
        elif user.role == 'AGENT':
            return Response({
                'role': 'AGENT',
                'collectes_a_faire': Collection.objects.filter(statut='PLANIFIEE').count(),
                'collectes_faites': Collection.objects.filter(statut='FAITE').count(),
                'total_kg': Collection.objects.filter(statut='FAITE').aggregate(t=Sum('poids_kg'))['t'] or 0,
                'tournees': CollectionSerializer(
                    Collection.objects.all().order_by('date_prevue')[:10], many=True
                ).data,
            })
        else:
            return Response({
                'role': 'ADMIN',
                'nb_clients': User.objects.filter(role='CLIENT').count(),
                'nb_agents': User.objects.filter(role='AGENT').count(),
                'abonnements_actifs': Subscription.objects.filter(statut='ACTIF').count(),
                'revenus_fcfa': Payment.objects.filter(statut='REUSSI').aggregate(t=Sum('montant'))['t'] or 0,
                'collectes_faites': Collection.objects.filter(statut='FAITE').count(),
                'demandes_en_attente': OnDemandRequest.objects.filter(statut='EN_ATTENTE').count(),
            })


# ==========================================
# CHATBOT & BENCHMARK ÉVALUATION (UC13, UC21)
# ==========================================
class ChatbotAskView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        res = repondre_chatbot(request.data.get('question', ''), use_llm=True)
        return Response(res)


class ChatbotEvaluateView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        dataset = request.data.get('dataset')
        if not dataset:
            dataset = [
                {'question': f.question, 'expected': f.reponse, 'hors_sujet': False}
                for f in FaqEntry.objects.all()
            ]
            dataset.append({
                'question': 'Quelle est la météo à Paris ?',
                'expected': "Je n'ai pas assez d'informations sur ce point, veuillez contacter le support EcoCollecte.",
                'hors_sujet': True,
            })

        use_llm = bool(request.data.get('use_llm', False))
        total = len(dataset)
        em_count = 0
        f1_sum = 0.0
        hors_sujet_total = 0
        hors_sujet_ok = 0
        details = []

        for item in dataset:
            pred = repondre_chatbot(item['question'], use_llm=use_llm)['reponse']
            exp = item['expected']

            pred_tokens = _normaliser_texte(pred)
            exp_tokens = _normaliser_texte(exp)

            if pred.strip().lower() == exp.strip().lower():
                em_count += 1

            common = set(pred_tokens) & set(exp_tokens)
            if pred_tokens and exp_tokens and common:
                prec = len(common) / len(set(pred_tokens))
                rec = len(common) / len(set(exp_tokens))
                f1 = 2 * prec * rec / (prec + rec)
            else:
                f1 = 0.0
            f1_sum += f1

            if item.get('hors_sujet'):
                hors_sujet_total += 1
                if 'assez d\'informations' in pred.lower() or 'support' in pred.lower():
                    hors_sujet_ok += 1

            details.append({'question': item['question'], 'f1': round(f1, 2), 'reponse': pred})

        return Response({
            'total_questions': total,
            'exact_match': round(em_count / max(1, total), 2),
            'f1_score': round(f1_sum / max(1, total), 2),
            'taux_prudence': round(hors_sujet_ok / max(1, hors_sujet_total), 2) if hors_sujet_total else 1.0,
            'details': details,
        })
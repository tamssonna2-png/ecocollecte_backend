from datetime import date
from django.test import TestCase
from rest_framework.test import APIClient
from .models import User, Plan, Subscription, Collection, FaqEntry


class EcoCollecteTests(TestCase):
    def setUp(self):
        self.client_api = APIClient()
        self.plan_std = Plan.objects.create(
            code='STANDARD', nom='Standard', tarif_mensuel=5000,
            quota_hebdo_kg=20.0, tarif_kg_supp=150, jours_max=2
        )
        self.client_user = User.objects.create_user(
            username='c@test.cm', email='c@test.cm', password='pass1234', role='CLIENT'
        )
        self.agent_user = User.objects.create_user(
            username='a@test.cm', email='a@test.cm', password='pass1234', role='AGENT'
        )
        self.admin_user = User.objects.create_user(
            username='adm@test.cm', email='adm@test.cm', password='pass1234', role='ADMIN'
        )
        FaqEntry.objects.create(
            question="Quel est le tarif de l'abonnement Standard ?",
            reponse="5 000 FCFA/mois pour 20 kg/semaine."
        )

    def test_auth_et_calcul_quota_excedent(self):
        Subscription.objects.create(client=self.client_user, plan=self.plan_std, statut='ACTIF')
        col = Collection.objects.create(
            client=self.client_user, date_prevue=date.today(), statut='PLANIFIEE'
        )
        # Un CLIENT ne doit pas pouvoir valider lui-même une collecte (403)
        self.client_api.force_authenticate(user=self.client_user)
        res_forbidden = self.client_api.patch(f'/api/v1/collections/{col.id}/', {'poids_kg': 25, 'statut': 'FAITE'})
        self.assertEqual(res_forbidden.status_code, 403)

        # Un AGENT saisit 25 kg -> excédent 5 kg -> frais = 5 * 150 = 750 FCFA
        self.client_api.force_authenticate(user=self.agent_user)
        res_ok = self.client_api.patch(f'/api/v1/collections/{col.id}/', {'poids_kg': 25, 'statut': 'FAITE'})
        self.assertEqual(res_ok.status_code, 200)
        self.assertEqual(res_ok.data['quota']['excedent_kg'], 5.0)
        self.assertEqual(res_ok.data['quota']['frais_supp'], 750)

    def test_paiement_active_abonnement(self):
        self.client_api.force_authenticate(user=self.client_user)
        res_sub = self.client_api.post('/api/v1/subscriptions/', {'plan': self.plan_std.id})
        self.assertEqual(res_sub.status_code, 201)
        payment_id = res_sub.data['payment']['id']

        res_pay = self.client_api.post('/api/v1/payments/', {'payment_id': payment_id, 'methode': 'MOBILE_MONEY'})
        self.assertEqual(res_pay.status_code, 200)
        self.assertEqual(res_pay.data['statut'], 'REUSSI')
        self.assertEqual(Subscription.objects.get(id=res_sub.data['subscription']['id']).statut, 'ACTIF')

    def test_chatbot_et_evaluation_benchmark(self):
        res_ask = self.client_api.post('/api/v1/chatbot/ask/', {'question': 'tarif abonnement standard'})
        self.assertEqual(res_ask.status_code, 200)
        self.assertIn('5 000 FCFA', res_ask.data['reponse'])

        self.client_api.force_authenticate(user=self.admin_user)
        res_eval = self.client_api.post('/api/v1/chatbot/evaluate/', {})
        self.assertEqual(res_eval.status_code, 200)
        self.assertGreater(res_eval.data['f1_score'], 0.5)
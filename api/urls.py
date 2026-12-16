from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from .views import (
    RegisterView, MeView, ZoneListView, PlanListView, SlotListView,
    SubscriptionListCreateView, SubscriptionSlotsView, QuotaCurrentView,
    OnDemandView, OnDemandAdminUpdateView, CollectionMineView, CollectionUpdateView,
    PaymentListCreateView, CollectorListCreateView, AssignmentView,
    DashboardView, ChatbotAskView, ChatbotEvaluateView,SendOtpView, VerifyOtpView
)

urlpatterns = [
    path('auth/register/', RegisterView.as_view()),
    path('auth/login/', TokenObtainPairView.as_view()),
    path('auth/refresh/', TokenRefreshView.as_view()),
    path('users/me/', MeView.as_view()),
    path('zones/', ZoneListView.as_view()),
    path('plans/', PlanListView.as_view()),
    path('slots/', SlotListView.as_view()),
    path('subscriptions/', SubscriptionListCreateView.as_view()),
    path('subscriptions/<int:pk>/slots/', SubscriptionSlotsView.as_view()),
    path('quota/current/', QuotaCurrentView.as_view()),
    path('ondemand/', OnDemandView.as_view()),
    path('ondemand/<int:pk>/', OnDemandAdminUpdateView.as_view()),
    path('collections/mine/', CollectionMineView.as_view()),
    path('collections/<int:pk>/', CollectionUpdateView.as_view()),
    path('payments/', PaymentListCreateView.as_view()),
    path('collectors/', CollectorListCreateView.as_view()),
    path('assignments/', AssignmentView.as_view()),
    path('dashboard/', DashboardView.as_view()),
    path('chatbot/ask/', ChatbotAskView.as_view()),
    path('chatbot/evaluate/', ChatbotEvaluateView.as_view()),
    path('auth/send-otp/', SendOtpView.as_view()),
    path('auth/verify-otp/', VerifyOtpView.as_view()),
]
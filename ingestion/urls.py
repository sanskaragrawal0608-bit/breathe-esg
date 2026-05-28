from django.urls import path
from . import views

urlpatterns = [
    # Auth
    path('auth/login/', views.login_view),
    path('auth/logout/', views.logout_view),
    path('auth/me/', views.me_view),

    # Dashboard
    path('dashboard/', views.dashboard_summary),

    # Ingestion
    path('ingest/', views.ingest_file),

    # Batches
    path('batches/', views.BatchListView.as_view()),
    path('batches/<uuid:pk>/', views.BatchDetailView.as_view()),
    path('batches/<uuid:batch_id>/lock/', views.lock_batch),

    # Records
    path('records/', views.RecordListView.as_view()),
    path('records/<uuid:pk>/', views.RecordDetailView.as_view()),
    path('records/<uuid:pk>/approve/', views.approve_record),
    path('records/<uuid:pk>/flag/', views.flag_record),
    path('records/bulk-approve/', views.bulk_approve),

    # Audit
    path('audit/', views.AuditTrailView.as_view()),
]

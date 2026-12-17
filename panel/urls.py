from django.urls import path

from . import views

app_name = "panel"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("entrar/", views.login_view, name="login"),
    path("sair/", views.logout_view, name="logout"),
    path("senha/", views.password_change, name="password"),

    path("passeios/", views.experience_list, name="experiences"),
    path("passeios/novo/", views.experience_edit, name="experience_new"),
    path("passeios/<int:pk>/", views.experience_edit, name="experience_edit"),
    path("passeios/<int:pk>/excluir/", views.experience_delete, name="experience_delete"),
    path("passeios/<int:pk>/alternar/<str:field>/", views.experience_toggle, name="experience_toggle"),
    path("passeios/<int:pk>/fotos/enviar/", views.photo_upload, name="photo_upload"),
    path("passeios/<int:pk>/fotos/ordem/", views.photo_reorder, name="photo_reorder"),
    path("passeios/<int:pk>/fotos/<int:photo_pk>/<str:action>/", views.photo_action, name="photo_action"),

    path("precos/", views.season_list, name="seasons"),
    path("precos/novo/", views.season_edit, name="season_new"),
    path("precos/<int:pk>/", views.season_edit, name="season_edit"),
    path("precos/<int:pk>/apagar/", views.season_delete, name="season_delete"),
    path("categorias/", views.category_list, name="categories"),
    path("categorias/nova/", views.category_edit, name="category_new"),
    path("categorias/<int:pk>/", views.category_edit, name="category_edit"),
    path("categorias/<int:pk>/alternar/", views.category_toggle, name="category_toggle"),

    path("reservas/", views.booking_list, name="bookings"),
    path("viagens/", views.trip_list, name="trips"),
    path("viagens/<int:pk>/<str:kind>/concluir/", views.trip_leg, name="trip_leg"),
    path("reservas/nova/", views.booking_create, name="booking_create"),
    path("reservas/<int:pk>/editar/", views.booking_edit, name="booking_edit"),
    path("reservas/<int:pk>/status/", views.booking_status, name="booking_status"),
    path("reservas/<int:pk>/financeiro/", views.booking_finance, name="booking_finance"),
    path("reservas/<int:pk>/movimentacao/", views.movement_add, name="movement_add"),
    path("movimentacoes/<int:pk>/apagar/", views.movement_delete, name="movement_delete"),
    path("reservas/<int:pk>/valores/", views.client_amounts, name="client_amounts"),
    path("vendas/despesas/nova/", views.expense_add, name="expense_add"),
    path("reservas/links/", views.booking_links, name="booking_links"),
    path("reservas/links/<int:pk>/apagar/", views.booking_link_delete, name="booking_link_delete"),
    path("reservas/<int:pk>/recibo/email/", views.receipt_email, name="receipt_email"),
    path("reservas/<int:pk>/pagamento/", views.payment_link_add, name="payment_link_add"),
    path("reservas/<int:pk>/email/", views.booking_email, name="booking_email"),
    path("extrato/", views.statement, name="statement"),
    path("reservas/pagamento/<int:pk>/cancelar/", views.payment_link_cancel, name="payment_link_cancel"),
    path("vendas/despesas/<int:pk>/apagar/", views.expense_delete, name="expense_delete"),
    path("vendas/", views.sales, name="sales"),
    path("reservas/<int:pk>/", views.booking_detail, name="booking_detail"),

    path("mensagens/", views.message_list, name="messages"),
    path("mensagens/<int:pk>/alternar/", views.message_toggle, name="message_toggle"),

    path("depoimentos/", views.testimonial_list, name="testimonials"),
    path("depoimentos/novo/", views.testimonial_edit, name="testimonial_new"),
    path("depoimentos/<int:pk>/", views.testimonial_edit, name="testimonial_edit"),
    path("depoimentos/<int:pk>/excluir/", views.testimonial_delete, name="testimonial_delete"),
    path("depoimentos/<int:pk>/publicar/", views.testimonial_toggle, name="testimonial_toggle"),

    path("configuracoes/", views.site_settings, name="settings"),
]

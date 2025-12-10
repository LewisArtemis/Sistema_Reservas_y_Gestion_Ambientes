from django.urls import path
from . import views

app_name = 'reservas'

urlpatterns = [
    path('', views.index, name='index'),  
    path('reservas/', views.lista_reservas, name='lista_reservas'),
    path('crear/', views.crear_reserva, name='crear_reserva'),
    path('<int:pk>/editar/', views.editar_reserva, name='editar_reserva'),
    path('<int:pk>/eliminar/', views.eliminar_reserva, name='eliminar_reserva'),

    path('manual/', views.manual_usuario, name='manual_usuario'),
    path('manual/descargar/', views.descargar_manual_pdf, name='descargar_manual_pdf'),

    path('reporte/pdf/', views.descargar_reporte_pdf, name='descargar_reporte_pdf'),

    path('reserva/<int:pk>/aprobar/', views.aprobar_reserva, name='aprobar_reserva'),
    path('reserva/<int:pk>/cancelar/', views.cancelar_reserva, name='cancelar_reserva'),

    path('calendario/', views.calendario_reservas, name='calendario_reservas'),
    path('api/ambiente/<int:ambiente_id>/dia/<int:anio>/<int:mes>/<int:dia>/',views.reservas_por_ambiente_dia, name='reservas_por_ambiente_dia'),
    path('crear-calendario/', views.crear_reserva_calendario, name='crear_reserva_calendario'),
    
    #URLS de novedades
    path('novedades/', views.lista_novedades, name='lista_novedades'),
    path('novedades/crear/', views.crear_novedad, name='crear_novedad'),
    path('novedades/crear/<int:ambiente_id>/', views.crear_novedad, name='crear_novedad_ambiente'),
    path('novedades/<int:pk>/', views.detalle_novedad, name='detalle_novedad'),
    path('novedades/<int:pk>/actualizar/', views.actualizar_estado_novedad, name='actualizar_estado_novedad'),
    path('novedades/evidencia/<int:pk>/eliminar/', views.eliminar_evidencia, name='eliminar_evidencia'),
]

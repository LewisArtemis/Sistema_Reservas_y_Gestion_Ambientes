from django.urls import reverse
from django.utils.timezone import localtime
from django.utils import timezone as dj_timezone
from datetime import datetime, timedelta
from django.utils import timezone
from calendar import monthrange
import io, json
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import FileResponse, HttpResponseForbidden, JsonResponse
from django.db.models import Q, Count

from ambientes.models import Ambiente
from .models import EvidenciaNovedad, Reserva, Novedad
from notificaciones.models import Notificacion
from .forms import ActualizarEstadoNovedadForm, ReservaForm, NovedadForm
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
import pytz

from django.db import transaction
from django.views.decorators.http import require_POST
from django.utils.dateparse import parse_datetime

def index(request):
    """Vista del index accesible para todos los usuarios."""
    return render(request, 'index.html')


@login_required
def lista_reservas(request):
    # Determinar qué reservas mostrar basado en el tipo de usuario
    if request.user.is_staff:
        reservas = Reserva.objects.select_related('usuario', 'ambiente').all()
        user_type = 'admin'
    else:
        reservas = Reserva.objects.select_related('ambiente').filter(usuario=request.user)
        user_type = 'user'

    #filtro por ambiente
    ambiente_id = request.GET.get('ambiente_id')
    if ambiente_id:
        try: 
            ambiente_id = int('ambiente_id')
            reservas =  reservas.filter(ambiente_id=ambiente_id)
        except (ValueError, TypeError):
            pass
    
    # Contadores para el dashboard
    total_reservas = reservas.count()
    reservas_pendientes = reservas.filter(estado='pendiente').count()
    reservas_aprobadas = reservas.filter(estado='aprobada').count()
    reservas_canceladas = reservas.filter(estado='cancelada').count()
    
    context = {
        'reservas': reservas,
        'total_reservas': total_reservas,
        'reservas_pendientes': reservas_pendientes,
        'reservas_aprobadas': reservas_aprobadas,
        'reservas_canceladas': reservas_canceladas,
        'user_type': user_type,
    }
    
    return render(request, 'reservas/lista_reservas.html', context)

#vista para crear reservas desde el calendario
def crear_reserva_calendario (request):
    try:
        if request.content_type == "application/json":
            payload = json.loads(request.body.decode('utf-8'))
        else:
            payload = request.POST
    except Exception:
        return JsonResponse({'status': 'error', 'message': 'playload invalido'}, status=400)
    
    ambiente_id = payload.get('ambiente_id') or payload.get('ambiente')
    if not ambiente_id:
        return JsonResponse({'status': 'error', 'message': 'Falta ambiente_id'}, status=400)
    
    #obtener fechas
    fechas = []
    if isinstance(payload, dict) and 'fechas' in payload:
        #espera lista
        raw_fechas = payload.get('fechas') or []
        if isinstance(raw_fechas, str):
            raw_fechas = [d.strip() for d in raw_fechas.split(',') if  d.strip()]
        fechas = raw_fechas
    else:
        #form single date
        if payload.get('fecha'):
            fechas = [payload.get('fechas')]
    
    if not fechas:
        return JsonResponse({'status': 'error', 'message': 'No se enviaron fechas'}, status=400)
    
    hora_inicio = payload.get('hora_inicio') or payload.get('horaInicial') or "08:00"
    hora_fin = payload.get('hora_fin') or payload.get('horaFinal') or "18:00"
    proposito = payload.get('proposito') or payload.get('proposito_text', 'Reserva creada desde calendario')

    #obtener ambiente
    try:
        ambiente = Ambiente.objects.get(id=ambiente_id)
    except Ambiente.DoesNotExist:
        return JsonResponse({'status': 'error', 'message': 'Ambiente no encontrado'}, status=404)
    
    creadas = []
    errores = []

    #crear reservas en transaccion parcial
    for fecha_str in fechas:
        try:
            #Normalizar formato a YYYY-MM-DD
            #formato datetime strings
            fecha_str = fecha_str.strip()
            fecha_inicio_dt = datetime.strptime(f"{fecha_str} {hora_inicio}", "%Y-%m-%d %H:%M")
            fecha_fin_dt = datetime.strptime(f"{fecha_str} {hora_fin}", "%Y-%m-%d %H:%M")

            #hacer aware
            if dj_timezone.is_naive(fecha_inicio_dt):
                fecha_inicio_dt = dj_timezone.make_aware(fecha_inicio_dt, dj_timezone.get_current_timezone())
            if dj_timezone.is_naive(fecha_fin_dt):
                fecha_fin_dt = dj_timezone.make_aware(fecha_fin_dt, dj_timezone.get_current_timezone())

            #construir instancia sin guardar para validar
            reserva = Reserva(
                ambiente=ambiente,
                usuario=request.user,
                fecha_inicio=fecha_inicio_dt,
                fecha_fin=fecha_fin_dt,
                proposito=proposito
            )

            with transaction.atomic():
                reserva.save()
            creadas.append({
                'fecha': fecha_str,
                'id': reserva.id,
                'fecha_inicio': reserva.fecha_inicio.isoformat(),
                'fecha_fin': reserva.fecha_fin.isoformat()
            })

        except Exception as e:
            errores.append({'fecha': fecha_str, 'error': str(e)})
    
    status_code = 201 if creadas else 400
    return JsonResponse({'status': 'ok' if creadas else 'error', 'creadas': errores, 'errores': 'errores'}, status=status_code)


@login_required
def crear_reserva(request):
    if request.method == 'POST':
        form = ReservaForm(request.POST)
        if form.is_valid():
            reserva = form.save(commit=False)
            reserva.usuario = request.user # Asigna el usuario actual a la reserva
            reserva.save()
            Notificacion.crear(
                usuario=request.user,
                titulo='Reserva Creada',
                mensaje=f'Tu reserva ha sido creada y está pendiente de aprobación.', # Mensaje sin ambiente.nombre
                tipo='reserva'
            )
            messages.success(request, '¡Reserva creada exitosamente!')
            return redirect('reservas:lista_reservas')
    else:
        form = ReservaForm()
    return render(request, 'reservas/crear_reserva.html', {'form': form})


@login_required
def editar_reserva(request, pk):
    reserva = get_object_or_404(Reserva, pk=pk)

    # Solo el dueño de la reserva o un superusuario pueden editar
    if reserva.usuario != request.user and not request.user.is_superuser:
        return HttpResponseForbidden("No tienes permiso para editar esta reserva.")

    # Lógica del modelo para verificar si la reserva es editable
    if not reserva.puede_ser_editada():
        messages.error(request, 'Esta reserva ya no puede ser editada.')
        return redirect('reservas:lista_reservas')

    if request.method == 'POST':
        form = ReservaForm(request.POST, instance=reserva)
        if form.is_valid():
            form.save()
            Notificacion.crear(
                usuario=request.user,
                titulo='Reserva Actualizada',
                mensaje=f'Tu reserva ha sido actualizada correctamente.', # Mensaje sin ambiente.nombre
                tipo='reserva'
            )
            messages.success(request, '¡Reserva actualizada exitosamente!')
            return redirect('reservas:lista_reservas')
    else:
        form = ReservaForm(instance=reserva)
    return render(request, 'reservas/editar_reserva.html', {'form': form})


@login_required
def eliminar_reserva(request, pk):
    reserva = get_object_or_404(Reserva, pk=pk)

    # Solo el dueño de la reserva o un superusuario pueden eliminar
    if reserva.usuario != request.user and not request.user.is_superuser:
        return HttpResponseForbidden("No tienes permiso para eliminar esta reserva.")

    if request.method == 'POST':
        # Se guardan los datos para la notificación antes de borrar
        # ambiente_nombre = reserva.ambiente.nombre
        fecha_inicio_str = reserva.fecha_inicio.strftime("%d/%m/%Y a las %H:%M")
        
        reserva.delete()
        Notificacion.crear(
            usuario=request.user,
            titulo='Reserva Eliminada',
            mensaje=f'Tu reserva del {fecha_inicio_str} ha sido eliminada.', # Mensaje sin ambiente_nombre
            tipo='reserva'
        )
        messages.success(request, 'Reserva eliminada correctamente.')
        return redirect('reservas:lista_reservas')
        
    return render(request, 'reservas/eliminar_reserva.html', {'reserva': reserva})

@login_required
def aprobar_reserva(request, pk):
    if not request.user.is_staff:
        messages.error(request, "No tienes permisos para aprobar reservas.")
        return redirect('reservas:lista_reservas')
    
    reserva = get_object_or_404(Reserva, pk=pk)
    reserva.estado = 'aprobada'
    reserva.aprobada_por = request.user
    reserva.fecha_aprobacion = timezone.now()
    reserva.save()

    Notificacion.crear(
        usuario = reserva.usuario,
        titulo = 'Reserva Aprobada',
        mensaje = f'Tu reserva para el {reserva.fecha_inicio.strftime("%d/%m/%Y")} ha sido aprobada. ',
        tipo = 'reserva'
    )
    messages.success(request, "Reserva aprobada exitosamente. ")
    return redirect('reservas: lista_reservas')

@login_required
def cancelar_reserva(request, pk):
    if not request.user.is_staff:
        messages.error(request, "No tienes permisos para cancelar reservas. ")
        return redirect('reservas:lista_reservas')
    
    reserva = get_object_or_404(Reserva, pk=pk)
    reserva.estado = 'cancelada'
    reserva.save()

    Notificacion.crear(
        usuario = reserva.usuario,
        titulo = 'Reserva Cancelada',
        mensaje = f'Tu reserva para el {reserva.fecha_inicio.strftime("%d/%m/%Y")} ha sido cancelada. ',
        tipo = 'reserva'
    )

    messages.success(request, "Reserva cancelada exitosamente. ")
    return redirect('reservas: lista_reservas ')

@login_required
def calendario_reservas(request):
    """Vista principal del calendario interactivo"""

    #Parametros de filtros
    mes = request.GET.get('mes', timezone.now().month)
    anio = request.GET.get('anio', timezone.now().year)
    ambiente_id = request.GET.get('ambiente_id')

    try:
        mes = int(mes)
        anio = int(anio)
    except (ValueError, TypeError):
        mes = timezone.now().month
        anio = timezone.now().year
    
    #Obtener Ambientes
    ambientes = Ambiente.objects.filter(activo=True).order_by('nombre')

    if ambiente_id:
        ambientes = ambientes.filter(id=ambiente_id)

    #Generar datos del Calendario
    primer_dia = datetime(anio, mes, 1)
    ultimo_dia_mes = monthrange(anio, mes)[1]

    #Lista de los dias del mes
    dias_mes = list(range(1, ultimo_dia_mes + 1))

    #Datos del calendario por ambiente
    calendario_data= []

    for ambiente in ambientes:
        #Reservas del ambiente para el mes
        reservas_mes = Reserva.objects.filter(
            ambiente = ambiente,
            fecha_inicio__year = anio,
            fecha_inicio__month = mes
        ).select_related('usuario')
    
        #Diccionario de disponibilidad por dia
        disponibilidad = {}
        for dia in dias_mes:
            fecha_dia = datetime(anio, mes, dia).date()

            #Reservas de ese dia
            reservas_dia = reservas_mes.filter(
                fecha_inicio__date__lte = fecha_dia,
                fecha_fin__date__gte = fecha_dia
            )

            if reservas_dia.exists():
                #contar por estado
                estados = reservas_dia.values('estado').annotate(count=Count('id'))

                #determinar el estado predominante
                if reservas_dia.filter(estado= 'aprobada').exists():
                    disponibilidad[dia] = 'aprobada'
                elif reservas_dia.filter(estado = 'pendiente').exists():
                    disponibilidad[dia] = 'pendiente'
                else:
                    disponibilidad[dia] = 'ocupado'
            else:
                disponibilidad[dia] = 'disponible'
        
        #Contar novedades activas
        novedades_count = Novedad.objects.filter(
            ambiente = ambiente,
            estado__in = ['reportada', 'en_revision', 'en_proceso']
        ).count()

        calendario_data.append({
            'ambiente': ambiente,
            'disponibilidad': disponibilidad,
            'novedades_count': novedades_count,
        })
    
    #Meses y años para navegación
    mes_anterior = mes - 1 if mes > 1 else 12
    anio_anterior = anio if mes > 1 else anio - 1

    mes_siguiente = mes + 1 if mes < 12 else 1
    anio_siguiente = anio if mes < 12 else anio + 1

    meses_espanol = [
        '', 'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio',
        'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'
    ]

    context = {
        'calendario_data': calendario_data,
        'dias_mes': dias_mes,
        'mes': mes,
        'anio': anio,
        'mes_nombre': meses_espanol[mes],
        'mes_anterior': mes_anterior,
        'anio_anterior': anio_anterior,
        'mes_siguiente': mes_siguiente,
        'anio_siguiente': anio_siguiente,
        'ambientes_filtro': Ambiente.objects.filter(activo=True).order_by('nombre'),
        'ambiente_seleccionado': ambiente_id,
    }
    return render(request, 'reservas/calendario_reservas.html', context)

@login_required
def reservas_por_ambiente_dia(request, ambiente_id, anio, mes, dia):
    """Vista AJAX robusta para obtener reservas de un ambiente en un día"""

    ambiente = get_object_or_404(Ambiente, id=ambiente_id)

    try:
        fecha = datetime(anio, mes, dia).date()
    except ValueError:
        return JsonResponse({
            'error': 'Fecha inválida'
        }, status=400)

    # Normalizar fechas naive → aware para evitar TypeError
    tz = dj_timezone.get_current_timezone()

    reservas = Reserva.objects.filter(
        ambiente=ambiente,
        fecha_inicio__date__lte=fecha,
        fecha_fin__date__gte=fecha
    ).select_related('usuario').order_by('fecha_inicio')

    reservas_data = []

    for r in reservas:

        # Normalizar timezone para evitar errores
        inicio = r.fecha_inicio
        fin = r.fecha_fin

        if dj_timezone.is_naive(inicio):
            inicio = dj_timezone.make_aware(inicio, tz)

        if dj_timezone.is_naive(fin):
            fin = dj_timezone.make_aware(fin, tz)

        reservas_data.append({
            'id': r.id,
            'usuario': r.usuario.get_full_name() or r.usuario.username,
            'fecha_inicio': inicio.strftime('%H:%M'),
            'fecha_fin': fin.strftime('%H:%M'),
            'proposito': r.proposito or '',
            'estado': r.estado,
            'estado_display': r.get_estado_display(),
            'puede_editar': r.usuario == request.user or request.user.is_staff,
        })

    return JsonResponse({
        'ambiente': ambiente.nombre,
        'fecha': fecha.strftime('%d/%m/%Y'),
        'reservas': reservas_data
    })


@login_required
def crear_novedad(request, ambiente_id=None):
    """Vista para crear novedades con evidencias"""
    if request.method == 'POST':
        form = NovedadForm(request.POST, request.FILES)

        if form.is_valid():
            #Guarda la novedad
            novedad = form.save(commit=False)
            novedad.creado_por = request.user
            novedad.save()

            #Procesa las imágenes de la evindecia
            evidencias = request.FILES.getlist('evidencias')

            for evidencia_file in evidencias:
                EvidenciaNovedad.objects.create(
                    novedad = novedad,
                    imagen = evidencia_file
                )
            
            #Notificaciones a coordinadores y administradores
            from usuarios.models import Usuario
            
            usuarios_notificiar = Usuario.objects.filter(
                Q(rol='coordinador') | Q(rol='administrador') | Q(is_staff=True)
            ).distinct()

            for usuario in usuarios_notificiar:
                #Notificación
                Notificacion.crear(
                    usuario = usuario,
                    titulo = f'Nueva Novedad: {novedad.get_tipo_display()}',
                    mensaje = f'Se ha reportado una novedad en {novedad.ambiente.nombre}.'
                            f'Reportado por: {novedad.usuario_reporta}.'
                            f'Detalle: {novedad.detalle[:100]}.',
                    tipo = 'alerta'
                )

                #Notificaión por correo
                try:
                    html_content = render_to_string('email/novedad_notification.html', {
                        'novedad': novedad,
                        'usuario': usuario,
                        'total_evidencias': evidencias.count() if evidencias else 0,
                    })

                    text_content = f"""
                    Nueva Novedad Reportada

                    Usuario que reporta: {novedad.usuario_reporta}
                    Ambiente: {novedad.ambiente.nombre}
                    Instructor Encargado: {novedad.instructor_encargado}
                    Tipo: {novedad.get_tipo_display()}
                    Fecha: {novedad.fecha_novedad.strftime('%d/%m/%y %H:%M')}
                    Detalle: {novedad.detalle}

                    Creado en el sistema por: {novedad.creado_por.get_full_name() or novedad.creado_por.username}
                    Fecha de Registro: {novedad.fecha_creacion.strftime('%d/%m/%Y %H:%M')}

                    Evidencias adjuntas: {len(evidencias)}
                    """

                    msg = EmailMultiAlternatives(
                        f'Nueva Novedad: {novedad.tipo} - {novedad.ambiente.nombre}',
                        text_content,
                        'noreply@sistemareservas.com',
                        [usuario.email]
                    )
                    msg.attach_alternative(html_content, "text/html")
                    msg.send(fail_silently=True)
                
                except Exception as e:
                    print(f"Error enviando correo: {e}")
            
            messages.success(request, 'Novedad reportada exitosamente.')
            return redirect('reservas:lista_novedades')
        else:
            messages.error(request, 'Por favor corrija los errores en el formulario.')
    else: 
        #Inicializar el formulario
        initial = {}
        if ambiente_id:
            initial['ambiente'] = ambiente_id
        
        initial['usuario_reporta'] = request.user.get_full_name() or request.user.username

        initial['fecha_novedad'] = timezone.now()

        form = NovedadForm(initial=initial)
        
    return render(request, 'reservas/crear_novedad.html', {
        'form': form,
        'ambiente_id': ambiente_id
        })

@login_required
def lista_novedades(request): 
    """Vista para listar novedades con filtros """

    if request.user.is_staff:
        novedades = Novedad.objects.all()
    else: 
        novedades = Novedad.objects.filter(reportado_por=request.user)
    
    #Filtros
    estado_filtro = request.GET.get('estado')
    tipo_filtro = request.GET.get('tipo')
    ambiente_filtro = request.GET.get('ambiente')
    instructor_filtro = request.GET.get('instructor')
    fecha_desde = request.GET.get('fecha_desde')
    fecha_hasta = request.GET.get('fecha_hasta')

    if estado_filtro:
        novedades = novedades.filter(estado=estado_filtro)
    if tipo_filtro:
        novedades = novedades.filter(tipo=tipo_filtro)
    if ambiente_filtro:
        novedades = novedades.filter(ambiente_id=ambiente_filtro)
    if instructor_filtro:
        novedades = novedades.filter(instructor_encargado__icontains=instructor_filtro)
    if fecha_desde:
        novedades = novedades.filter(fecha_novedad__gte=fecha_desde)
    if fecha_hasta:
        novedades = novedades.filter(fecha_novedad__lte=fecha_hasta)
    
    novedades = novedades.select_related('ambiente', 'creado_por', 'resuelto_por').prefetch_related('evidencias').order_by('-fecha_reporte')

    #Estadisticas
    total_novedades = novedades.count()
    novedades_reportadas = novedades.filter(estado='reportada').count()
    novedades_resueltas = novedades.filter(estado='resuelta').count()
    novedades_en_proceso = novedades.filter(estado='en_proceso').count()

    context = {
        'novedades': novedades,
        'ambientes': Ambiente.objects.filter(activo=True).order_by('nombre'),
        'estado_filtro': estado_filtro,
        'tipo_filtro': tipo_filtro,
        'ambiente_filtro': ambiente_filtro,
        'instructor_filtro': instructor_filtro,
        'fecha_desde': fecha_desde,
        'fecha_hasta': fecha_hasta,
        'total_novedades': total_novedades,
        'novedades_reportadas': novedades_reportadas,
        'novedades_resueltas': novedades_resueltas,
        'novedades_en_proceso': novedades_en_proceso,
    }
    return render(request, 'reservas/lista_novedades.html', context)

@login_required
def detalle_novedad(request, pk):
    """Vista para ver el detalle completo de una novedad"""

    novedad = get_object_or_404(Novedad.objects.prefetch_related('evidencias'), pk=pk)

    if not (request.user.is_staff or novedad.creado_por == request.user):
        messages.error(request, 'No tienes permisos para ver esta novedad.')
        return redirect('reservas:lista_novedades')
    
    evidencias = novedad.evidencias.all()

    context = {
        'novedad': novedad,
        'evidencias': evidencias,
        'total_evidencias': evidencias.count(),
    }
    return render(request, 'reservas/detalle_novedad.html', context)

@login_required
def actualizar_estado_novedad(request, pk):
    """Vista para actualizar estado de novedad (solo staff)"""

    if not request.user.is_staff:
        messages.error(request, 'No tienes permisos para actualizar novedades.')
        return redirect('reservas:lista_novedades')
    
    novedad = get_object_or_404(Novedad, pk=pk)

    if request.method == 'POST':
        form = ActualizarEstadoNovedadForm(request.POST, instance=novedad)

        if form.is_valid():
            novedad = form.save(commit=False)

            #Si se marca como resuelta, registrar datos de resolución
            if novedad.estado == 'resuelta' and not novedad.fecha_resolucion:
                novedad.fecha_resolucion = timezone.now()
                novedad.resuelto_por = request.user
            
            novedad.save()

            #Notificar al creador de la novedad
            Notificacion.crear(
                usuario = novedad.creado_por,
                titulo = f'Actualización de la Novedad: {novedad.tipo}',
                mensaje = f'La novedad reportada en {novedad.ambiente.nombre}'
                        f'ha sido actualizada a: {novedad.get_estado_display()}.'
                        f'{novedad.notas_resolucion}',
                tipo='alerta'
            )

            messages.success(request, 'Estado de novedad actualizado correctamente.')
            return redirect('reservas:detalle_novedad', pk=pk)
        else: messages.error(request, 'Error al actualizar el estado. ')
    return redirect('reservas:detalle_novedad', pk=pk)

@login_required
def eliminar_evidencia(request, pk):
    """Vista para eliminar una evidencia (solo staff o el creador de la novedad)"""

    evidencia = get_object_or_404(EvidenciaNovedad, pk=pk)
    novedad = evidencia.novedad

    #Solo el dueño de la novedad o un superusuario pueden eliminar
    if not (request.user.is_staff or novedad.creado_por == request.user):
        messages.error(request, 'No tienes permisos para eliminar esta evidencia.')
        return redirect('reservas:detalle_novedad', pk=novedad.pk)
    
    if request.method == 'POST':
        #Eliminar el archivo fisico
        evidencia.imagen.delete(save=False)
        evidencia.delete()

        messages.success(request, 'Evidencia eliminada correctamente.')
        return redirect('reservas:detalle_novedad', pk=novedad.pk)
    
    return redirect(request, 'reservas/confirmar_eliminar_evidencia.html', {
        'evidencia': evidencia,
        'novedad': novedad
    })

@login_required
def descargar_reporte_pdf(request):
    # Crear el buffer de bytes para el PDF
    buffer = io.BytesIO()
    
    # Crear el documento PDF
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    elements = []
    styles = getSampleStyleSheet()
    
    # Título
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=16,
        spaceAfter=30,
        alignment=1  # Centrado
    )
    elements.append(Paragraph("Reporte de Reservas", title_style))
    
    # Obtener las reservas
    if request.user.is_staff:
        reservas = Reserva.objects.select_related('usuario', 'ambiente').all()
    else:
        reservas = Reserva.objects.filter(usuario=request.user).select_related('ambiente')
    
    # Datos para la tabla
    data = [['Ambiente', 'Fecha Inicio', 'Fecha Fin', 'Estado']]  # Encabezados
    for reserva in reservas:
        data.append([
            reserva.ambiente.nombre,
            reserva.fecha_inicio.strftime("%d/%m/%Y %H:%M"),
            reserva.fecha_fin.strftime("%d/%m/%Y %H:%M"),
            reserva.get_estado_display()
        ])
    
    # Crear tabla
    table = Table(data)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.green),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 12),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
        ('TEXTCOLOR', (0, 1), (-1, -1), colors.black),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 10),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    
    elements.append(table)
    
    # Generar PDF
    doc.build(elements)
    
    # Preparar respuesta
    buffer.seek(0)
    return FileResponse(
        buffer,
        as_attachment=True,
        filename=f'reporte_reservas_{timezone.now().strftime("%Y%m%d_%H%M")}.pdf',
        content_type='application/pdf'
    )

def manual_usuario(request):
    """Vista para mostrar el manual de usuario en HTML."""
    return render(request, 'manual/manual_usuario.html')

def descargar_manual_pdf(request):
    """
    Versión simplificada que devuelve una vista HTML en lugar de PDF
    """
    return render(request, 'manual/manual_usuario.html')


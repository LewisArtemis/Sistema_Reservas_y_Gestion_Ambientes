from django.db import models
from django.conf import settings
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.utils import timezone as dj_timezone

class Reserva(models.Model):
    ESTADOS = [
        ('pendiente', 'Pendiente'),
        ('aprobada', 'Aprobada'),
        ('cancelada', 'Cancelada'),
        ('completada', 'Completada'),
    ]

    ambiente = models.ForeignKey('ambientes.Ambiente', on_delete=models.PROTECT, related_name='reservas')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='reservas')

    fecha_inicio = models.DateTimeField()
    fecha_fin = models.DateTimeField()
    proposito = models.TextField()
    numero_asistentes = models.PositiveIntegerField(blank=True, null=True)
    estado = models.CharField(max_length=20, choices=ESTADOS, default='pendiente')
    observaciones = models.TextField(blank=True)
    aprobada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete = models.SET_NULL,
        null = True,
        blank = True,
        related_name = 'reservas_aprobadas'
    )
    fecha_aprobacion = models.DateTimeField(null = True, blank = True)
    fecha_creacion = models.DateTimeField(auto_now_add =True)

    class Meta:
        verbose_name = 'Reserva'
        verbose_name_plural = 'Reservas'
        db_table = 'reservas'
        ordering = ['-fecha_inicio']
    
    def clean(self):
        tz = dj_timezone.get_current_timezone()

        if self.fecha_inicio and dj_timezone.is_naive(self.fecha_inicio):
            self.fecha_inicio = dj_timezone.make_aware(self.fecha_inicio, tz)

        if self.fecha_fin and dj_timezone.is_naive(self.fecha_fin):
            self.fecha_fin = dj_timezone.make_aware(self.fecha_fin, tz)

        if self.fecha_fin and self.fecha_inicio and self.fecha_fin <= self.fecha_inicio:
            raise ValidationError('La fecha de fin debe ser posterior a la fecha de inicio. ')
        
        if self.pk is None and self.fecha_inicio and self.fecha_inicio < timezone.now():
            raise ValidationError('No se puede crear una reserva con fecha de inicio en el pasado.')
        
        if self.ambiente and self.fecha_inicio and self.fecha_fin:
            if not self.ambiente.esta_disponible(self.fecha_inicio, self.fecha_fin, exclude_reserva_id=self.pk):
                raise ValidationError('El ambiente no está disponible en el horario seleccionado.')
    
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
    
    def duracion_horas(self):
        if self.fecha_fin and self.fecha_inicio:
            delta = self.fecha_fin - self.fecha_inicio
            return delta.total_seconds() / 3600
        return 0
    
    def puede_ser_editada(self):
        return self.estado in ['pendiente', 'aprobada'] and self.fecha_inicio > timezone.now()
    
    def puede_ser_cancelada(self):
        return self.estado in ['pendiente', 'aprobada'] and self.fecha_inicio > timezone.now()
    
    def __str__(self):
        return f"Reserva {self.id} - {self.ambiente.nombre} ({self.fecha_inicio.strftime('%d/%m/%Y %H:%M')})"
    
class Novedad(models.Model):
    TIPOS = [
        ('incidente', 'Incidente'),
        ('mantenimiento', 'Mantenimiento'),
        ('danio', 'Daño'),
        ('fata_implementos', 'Falta de Implementos'),
        ('otro', 'Otro'),
    ]

    ESTADOS = [
        ('reportada', 'Reportada'),
        ('en_revision', 'En Revisión'),
        ('en_proceso', 'En Proceso'),
        ('resuelta', 'Resuelta'),
    ]
    
    usuario_reporta = models.CharField(max_length=100, verbose_name='Usuario que reporta la novedad')
    
    ambiente = models.ForeignKey(
        'ambientes.Ambiente', 
        on_delete=models.CASCADE, 
        related_name='novedades'
        )
    
    instructor_encargado = models.CharField(max_length=50, verbose_name='Instructor encargado')

    fecha_novedad = models.DateTimeField(verbose_name='Fecha de la novedad')
    tipo = models.CharField(max_length=30, choices=TIPOS, verbose_name='Tipo de la novedad')
    detalle = models.TextField(verbose_name='Detalle de la novedad')

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete = models.PROTECT,
        related_name = 'novedades_creadas'
    )

    reserva = models.ForeignKey(
        'Reserva',
        on_delete=models.SET_NULL,
        null=True,
        related_name='novedades'
    )

    estado = models.CharField(max_length=30, choices=ESTADOS, default='reportada', verbose_name='Estados de la novedad')

    #Fechas de control
    fecha_reporte = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)
    fecha_resolucion = models.DateTimeField(null=True, blank=True)

    #Resolucion
    resuelto_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete = models.SET_NULL,
        null =True,
        blank = True,
        related_name = 'novedades_resueltas'
    )
    notas_resolucion = models.TextField(blank=True)


    class Meta:
        verbose_name = 'Novedad'
        verbose_name_plural = 'Novedades'
        db_table = 'novedades'
        ordering = ['-fecha_reporte']
    
    def __str__(self):
        return f"{self.tipo.capitalize()} - {self.ambiente.nombre} ({self.fecha_novedad.strftime('%d/%m/%Y')})"
    
class EvidenciaNovedad(models.Model):
    """Modelo para almacenar lass evidencias (imágenes) de las novedades"""

    novedad = models.ForeignKey(
        Novedad,
        on_delete = models.CASCADE,
        related_name = 'evidencias'
    )

    imagen = models.ImageField(
        upload_to = 'novedades/evidencias/%Y/%m/%d',
        verbose_name = 'Imagen de evindencia'
    )

    descripcion = models.CharField(
        max_length= 255,
        blank = True,
        verbose_name = 'Descripción de la evidencia'
    )

    fecha_subida = models.DateTimeField(auto_now_add = True)

    class Meta:
        verbose_name = 'Evidencia de Novedad'
        verbose_name_plural = 'Evidencias de Novedades'
        db_table = 'evidencias_novedades'
        ordering = ['-fecha_subida']

    
    def __str__(self):
        return f"Evidencia {self.id} - Novedad {self.novedad.id}"
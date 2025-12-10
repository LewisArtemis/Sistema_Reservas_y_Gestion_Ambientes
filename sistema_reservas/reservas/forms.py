from django import forms

from ambientes.models import Ambiente
from .models import Reserva, Novedad

class ReservaForm(forms.ModelForm):
    class Meta:
        model = Reserva
        fields = ['ambiente', 'fecha_inicio', 'fecha_fin', 'proposito', 'numero_asistentes']
        widgets = {
            'fecha_inicio': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'fecha_fin': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        }

class NovedadForm(forms.ModelForm):
    #Campo para las evidencias (imágenes)

    evidencias = forms.FileField(
        required = False,
        widget = forms.FileInput(attrs={
            'accept': 'image/*',
            'class': 'form-control',
            'id': 'id_evidencias'
        }),
        label='Adjuntar evidencias(Opcional)',
        help_text = 'Puede adjuntar imagenes JPG, PNG, entre otros.'
    )
    class Meta:
        model = Novedad
        fields = ['usuario_reporta', 'ambiente', 'instructor_encargado', 'fecha_novedad', 'tipo', 'detalle']
        widgets = {
            'usuario_reporta': forms.TextInput(attrs= {
                'class': 'form-control',
                'placeholder': 'Nombre Completo del Usuario que reporta'
            }),
            'ambiente': forms.Select(attrs={
                'class': 'form-select'
            }),
            'instructor_encargado': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Nombre del instructor encargado del ambiente'
            }),
            'fecha_novedad': forms.DateTimeInput(attrs={
                'type': 'datetime-local',
                'class': 'form-control'
            }),
            'tipo': forms.Select(attrs={
                'class': 'from-Select'
            }),
            'detalle': forms.Textarea(attrs={
                'rows': 5,
                'class': 'form-control',
                'placeholder': 'Describa detalladamente la novedad que reporta'
            }),
        }

        labels = {
            'usuario_reporta': 'Usuario que reporta',
            'ambiente': 'Ambiente',
            'instrcutor_encargado': 'Instructor encargado',
            'fecha_novedad':'Fecha de la novedad',
            'tipo': 'Tipo de la novedad',
            'detalle': 'Detalle de la Novedad',
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        #Filtra solo ambientes activos
        self.fields['ambiente'].queryset = Ambiente.objects.filter(activo=True).order_by('nombre')

class ActualizarEstadoNovedadForm(forms.ModelForm):

    class Meta:
        model = Novedad
        fields = ['estado', 'notas_resolucion']

        widgets = {
            'estado': forms.Select(attrs={
                'class': 'form-Select'
            }),
            'notas_resolucion': forms.Textarea(attrs={
                'rows':4,
                'class': 'form-control',
                'placeholder': 'Agregar notas sobre la resolucion'
            }),
        }


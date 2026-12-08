from django import template

from bookings.text import tidy_notes

register = template.Library()


@register.filter
def tidy(text):
    return tidy_notes(text)

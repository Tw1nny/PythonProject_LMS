"""
Пагинация списков учебных материалов.

MaterialsPagination — страничная пагинация: по умолчанию 10 элементов
на страницу, размер можно менять параметром ?page_size= (не больше 50).
Подключается к контроллерам параметром pagination_class.
"""

from rest_framework.pagination import PageNumberPagination


class MaterialsPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 50
